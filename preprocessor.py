"""
Raster Preprocessor - Universal raster data preprocessing tool
Features:
1. Quality filtering based on QA bands (with interactive selection)
2. Projection transformation
3. Study area clipping
"""

import os
import re
import json
import glob
import argparse
from typing import List, Dict, Optional, Tuple
from tqdm import tqdm
from collections import Counter

import numpy as np
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling
from rasterio.mask import mask
from rasterio.crs import CRS
import geopandas as gpd


def parse_legend_from_metadata(legend_str: str) -> Dict[int, str]:
    """
    Parse Legend string from raster metadata.
    
    Example input:
        Rank Keys:
                [-1]:  Fill/No Data-Not Processed.
                 [0]:  Good data      - Use with confidence
                 [1]:  Marginal data  - Useful, but look at other QA information   
                 [2]:  Snow/Ice       - Target covered with snow/ice
                 [3]:  Cloudy         - Target not visible, covered with cloud
    
    Args:
        legend_str: Legend string from metadata
        
    Returns:
        Dictionary mapping values to descriptions
    """
    legend = {}
    
    # Pattern: [value]: description
    pattern = r'\[(-?\d+)\]:\s*(.+)'
    
    for line in legend_str.split('\n'):
        match = re.search(pattern, line)
        if match:
            value = int(match.group(1))
            description = match.group(2).strip()
            legend[value] = description
    
    return legend


def extract_legend_from_raster(qa_path: str) -> Tuple[str, Dict[int, str]]:
    """
    Extract legend information from raster metadata.
    
    Args:
        qa_path: Path to QA raster
        
    Returns:
        Tuple of (qa_name, legend_dict)
    """
    with rasterio.open(qa_path) as src:
        # Get band tags
        tags = src.tags(1)
        
        # Get dataset name
        qa_name = tags.get('long_name', os.path.basename(qa_path))
        
        # Try to get Legend from tags
        legend_str = tags.get('Legend', '')
        
        if legend_str:
            legend = parse_legend_from_metadata(legend_str)
            if legend:
                return qa_name, legend
        
        # Fallback: try valid_range and _FillValue
        valid_range = tags.get('valid_range', '')
        fill_value = tags.get('_FillValue', '')
        
        if valid_range:
            try:
                # Parse valid_range like "[0, 3]"
                range_match = re.search(r'\[(-?\d+),\s*(-?\d+)\]', valid_range)
                if range_match:
                    min_val = int(range_match.group(1))
                    max_val = int(range_match.group(2))
                    legend = {}
                    for v in range(min_val, max_val + 1):
                        legend[v] = f'Value {v}'
                    if fill_value:
                        try:
                            fill_v = int(float(fill_value))
                            legend[fill_v] = 'No Data / Fill Value'
                        except:
                            pass
                    return qa_name, legend
            except:
                pass
        
        # No legend found
        return qa_name, {}


def analyze_qa_band(qa_path: str) -> Dict:
    """
    Analyze QA band and return pixel value distribution.
    
    Args:
        qa_path: Path to QA raster
        
    Returns:
        Analysis result dictionary
    """
    with rasterio.open(qa_path) as src:
        qa_data = src.read(1)
        total_pixels = qa_data.size
        
        # Get unique values and counts
        unique, counts = np.unique(qa_data, return_counts=True)
        distribution = dict(zip(unique.tolist(), counts.tolist()))
        
        # Extract legend from raster metadata
        qa_name, legend = extract_legend_from_raster(qa_path)
        
        # Build distribution with descriptions
        distribution_detailed = []
        for value, count in sorted(distribution.items()):
            percent = round(count / total_pixels * 100, 2)
            description = legend.get(value, 'Unknown')
            distribution_detailed.append({
                'value': value,
                'count': count,
                'percent': percent,
                'description': description
            })
        
        return {
            'file': qa_path,
            'qa_type': qa_name,
            'total_pixels': total_pixels,
            'distribution': distribution_detailed,
            'legend': legend
        }


def format_qa_analysis(analysis: Dict) -> str:
    """
    Format QA analysis for display.
    
    Args:
        analysis: Analysis result dictionary
        
    Returns:
        Formatted string
    """
    lines = []
    lines.append("=" * 70)
    lines.append("QA BAND ANALYSIS REPORT")
    lines.append("=" * 70)
    lines.append(f"")
    lines.append(f"File: {analysis['file']}")
    lines.append(f"QA Type: {analysis['qa_type']}")
    lines.append(f"Total Pixels: {analysis['total_pixels']:,}")
    lines.append(f"")
    lines.append("-" * 70)
    lines.append("Pixel Value Distribution:")
    lines.append("-" * 70)
    lines.append(f"{'Value':<8} {'Count':>12} {'Percent':>10}  Description")
    lines.append("-" * 70)
    
    for item in analysis['distribution']:
        value_str = f"{item['value']}"
        count_str = f"{item['count']:,}"
        percent_str = f"{item['percent']}%"
        lines.append(f"{value_str:<8} {count_str:>12} {percent_str:>10}  {item['description']}")
    
    lines.append("-" * 70)
    lines.append("")
    lines.append("Value Legend:")
    for value, desc in sorted(analysis['legend'].items()):
        lines.append(f"  {value:>3} = {desc}")
    
    lines.append("")
    lines.append("=" * 70)
    
    return "\n".join(lines)


def parse_qa_filter(filter_str: str) -> callable:
    """
    Parse QA filter string into a callable function.
    
    Supported formats:
    - "value in [0]" -> keep values in list
    - "value in [0, 1]" -> keep values in list
    - "value < 2" -> keep values less than threshold
    - "value == 0" -> keep values equal to threshold
    
    Args:
        filter_str: Filter condition string
        
    Returns:
        Callable function that returns True for valid pixels
    """
    filter_str = filter_str.strip()
    
    # Pattern: value in [x, y, z]
    in_match = re.match(r'value\s+in\s+\[([\d,\s-]+)\]', filter_str)
    if in_match:
        values = [int(v.strip()) for v in in_match.group(1).split(',')]
        return lambda x: np.isin(x, values)
    
    # Pattern: value < x
    lt_match = re.match(r'value\s*<\s*(-?\d+)', filter_str)
    if lt_match:
        threshold = int(lt_match.group(1))
        return lambda x: x < threshold
    
    # Pattern: value <= x
    le_match = re.match(r'value\s*<=\s*(-?\d+)', filter_str)
    if le_match:
        threshold = int(le_match.group(1))
        return lambda x: x <= threshold
    
    # Pattern: value == x
    eq_match = re.match(r'value\s*==\s*(-?\d+)', filter_str)
    if eq_match:
        threshold = int(eq_match.group(1))
        return lambda x: x == threshold
    
    # Pattern: value > x
    gt_match = re.match(r'value\s*>\s*(-?\d+)', filter_str)
    if gt_match:
        threshold = int(gt_match.group(1))
        return lambda x: x > threshold
    
    raise ValueError(f"Cannot parse filter: {filter_str}")


def match_qa_files(input_files: List[str], qa_pattern: str) -> Dict[str, str]:
    """
    Match input files with corresponding QA files.
    
    Args:
        input_files: List of input file paths
        qa_pattern: Glob pattern for QA files
        
    Returns:
        Dictionary mapping input files to QA files
    """
    qa_files = glob.glob(qa_pattern)
    qa_files = [os.path.normpath(f) for f in qa_files]
    
    mapping = {}
    for input_file in input_files:
        input_name = os.path.basename(input_file)
        input_base = re.sub(r'_\d+m_\d+_days_.*', '', input_name)
        input_base = re.sub(r'\.tif$', '', input_base)
        
        for qa_file in qa_files:
            qa_name = os.path.basename(qa_file)
            qa_base = re.sub(r'_\d+m_\d+_days_.*', '', qa_name)
            qa_base = re.sub(r'\.tif$', '', qa_base)
            
            if input_base == qa_base:
                mapping[input_file] = qa_file
                break
    
    return mapping


def filter_by_quality(
    input_path: str,
    qa_path: str,
    output_path: str,
    filter_func: callable,
    nodata_value: float = -9999
) -> Dict:
    """
    Filter raster pixels based on QA band.
    
    Args:
        input_path: Path to input raster
        qa_path: Path to QA raster
        output_path: Path to output raster
        filter_func: Function to determine valid pixels
        nodata_value: Value for filtered pixels
        
    Returns:
        Statistics dictionary
    """
    with rasterio.open(input_path) as src:
        data = src.read(1)
        profile = src.profile.copy()
        original_nodata = src.nodata
        
    with rasterio.open(qa_path) as qa_src:
        qa_data = qa_src.read(1)
    
    # Create mask for valid pixels
    valid_mask = filter_func(qa_data)
    
    # Also exclude original nodata
    if original_nodata is not None:
        valid_mask = valid_mask & (data != original_nodata)
    
    # Apply filter
    filtered_data = np.where(valid_mask, data, nodata_value)
    
    # Update profile
    profile['nodata'] = nodata_value
    
    # Write output
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with rasterio.open(output_path, 'w', **profile) as dst:
        dst.write(filtered_data, 1)
    
    # Calculate statistics
    total_pixels = data.size
    valid_pixels = np.sum(valid_mask)
    filtered_pixels = total_pixels - valid_pixels
    
    return {
        'total_pixels': int(total_pixels),
        'valid_pixels': int(valid_pixels),
        'filtered_pixels': int(filtered_pixels),
        'valid_percent': round(valid_pixels / total_pixels * 100, 2)
    }


def transform_projection(
    input_path: str,
    output_path: str,
    target_crs: int,
    resample_method: str = 'nearest'
) -> Dict:
    """
    Transform raster to target CRS.
    
    Args:
        input_path: Path to input raster
        output_path: Path to output raster
        target_crs: Target CRS EPSG code
        resample_method: Resampling method (nearest/bilinear/cubic)
        
    Returns:
        Statistics dictionary
    """
    resample_map = {
        'nearest': Resampling.nearest,
        'bilinear': Resampling.bilinear,
        'cubic': Resampling.cubic
    }
    resampling = resample_map.get(resample_method, Resampling.nearest)
    
    with rasterio.open(input_path) as src:
        src_crs = src.crs
        
        # Calculate transform for target CRS
        transform, width, height = calculate_default_transform(
            src.crs,
            CRS.from_epsg(target_crs),
            src.width,
            src.height,
            *src.bounds
        )
        
        # Update profile
        profile = src.profile.copy()
        profile.update({
            'crs': CRS.from_epsg(target_crs),
            'transform': transform,
            'width': width,
            'height': height
        })
        
        # Write output
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with rasterio.open(output_path, 'w', **profile) as dst:
            for band in range(1, src.count + 1):
                reproject(
                    source=rasterio.band(src, band),
                    destination=rasterio.band(dst, band),
                    src_transform=src.transform,
                    src_crs=src.crs,
                    dst_transform=transform,
                    dst_crs=CRS.from_epsg(target_crs),
                    resampling=resampling
                )
    
    return {
        'source_crs': str(src_crs),
        'target_crs': f'EPSG:{target_crs}',
        'resample_method': resample_method,
        'new_dimensions': f'{width}x{height}'
    }


def clip_to_shapefile(
    input_path: str,
    output_path: str,
    shapefile_path: str
) -> Dict:
    """
    Clip raster to shapefile boundary.
    
    Args:
        input_path: Path to input raster
        output_path: Path to output raster
        shapefile_path: Path to clipping shapefile
        
    Returns:
        Statistics dictionary
    """
    # Read shapefile
    gdf = gpd.read_file(shapefile_path)
    
    with rasterio.open(input_path) as src:
        # Transform shapefile CRS to match raster CRS
        if gdf.crs != src.crs:
            gdf = gdf.to_crs(src.crs)
        
        # Clip using shapefile geometry
        out_image, out_transform = mask(
            src,
            gdf.geometry,
            crop=True
        )
        
        # Update profile
        profile = src.profile.copy()
        profile.update({
            'height': out_image.shape[1],
            'width': out_image.shape[2],
            'transform': out_transform
        })
        
        # Write output
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with rasterio.open(output_path, 'w', **profile) as dst:
            dst.write(out_image)
    
    return {
        'original_size': f'{src.width}x{src.height}',
        'clipped_size': f'{profile["width"]}x{profile["height"]}',
        'shapefile': os.path.basename(shapefile_path),
        'shapefile_crs_transformed': gdf.crs != src.crs
    }


def process_single_file(
    input_path: str,
    output_dir: str,
    qa_path: Optional[str] = None,
    qa_filter: Optional[str] = None,
    nodata_value: float = -9999,
    target_crs: Optional[int] = None,
    resample_method: str = 'nearest',
    clip_shapefile: Optional[str] = None
) -> Dict:
    """
    Process a single raster file with all enabled operations.
    
    Args:
        input_path: Path to input raster
        output_dir: Output directory
        qa_path: Path to QA raster (optional)
        qa_filter: QA filter condition (optional)
        nodata_value: Value for filtered pixels
        target_crs: Target CRS EPSG code (optional)
        resample_method: Resampling method
        clip_shapefile: Path to clipping shapefile (optional)
        
    Returns:
        Processing result dictionary
    """
    input_name = os.path.basename(input_path)
    base_name = os.path.splitext(input_name)[0]
    
    current_path = input_path
    temp_files = []
    result = {
        'input_file': input_path,
        'operations': []
    }
    
    try:
        # Step 1: Quality filtering
        if qa_path and qa_filter:
            filter_func = parse_qa_filter(qa_filter)
            temp_path = os.path.join(output_dir, f'{base_name}_filtered.tif')
            stats = filter_by_quality(current_path, qa_path, temp_path, filter_func, nodata_value)
            result['operations'].append({'type': 'quality_filter', 'stats': stats})
            if current_path != input_path:
                temp_files.append(current_path)
            current_path = temp_path
        
        # Step 2: Projection transformation
        if target_crs:
            temp_path = os.path.join(output_dir, f'{base_name}_reprojected.tif')
            stats = transform_projection(current_path, temp_path, target_crs, resample_method)
            result['operations'].append({'type': 'projection_transform', 'stats': stats})
            if current_path != input_path:
                temp_files.append(current_path)
            current_path = temp_path
        
        # Step 3: Clipping
        if clip_shapefile:
            temp_path = os.path.join(output_dir, f'{base_name}_clipped.tif')
            stats = clip_to_shapefile(current_path, temp_path, clip_shapefile)
            result['operations'].append({'type': 'clip', 'stats': stats})
            if current_path != input_path:
                temp_files.append(current_path)
            current_path = temp_path
        
        # Rename final output
        final_path = os.path.join(output_dir, f'{base_name}_processed.tif')
        if current_path != final_path:
            import shutil
            shutil.move(current_path, final_path)
        
        result['output_file'] = final_path
        result['status'] = 'success'
        
    except Exception as e:
        result['status'] = 'error'
        result['error'] = str(e)
    
    finally:
        # Clean up temp files
        for temp_file in temp_files:
            if os.path.exists(temp_file):
                os.remove(temp_file)
    
    return result


def preprocess(config: Dict) -> Dict:
    """
    Main preprocessing function.
    
    Args:
        config: Configuration dictionary with all parameters
        
    Returns:
        Processing result dictionary
    """
    # Parse input files
    input_pattern = config.get('input_files', '')
    input_files = glob.glob(input_pattern)
    input_files = [os.path.normpath(f) for f in input_files]
    
    if not input_files:
        return {
            'status': 'error',
            'message': f'No files found matching: {input_pattern}'
        }
    
    output_dir = config.get('output_dir', './output')
    os.makedirs(output_dir, exist_ok=True)
    
    # Match QA files if provided
    qa_mapping = {}
    if config.get('qa_files'):
        qa_mapping = match_qa_files(input_files, config['qa_files'])
    
    # Process each file
    results = []
    for input_file in tqdm(input_files, desc='Processing files'):
        qa_file = qa_mapping.get(input_file)
        
        result = process_single_file(
            input_path=input_file,
            output_dir=output_dir,
            qa_path=qa_file,
            qa_filter=config.get('qa_filter'),
            nodata_value=config.get('nodata_value', -9999),
            target_crs=config.get('target_crs'),
            resample_method=config.get('resample_method', 'nearest'),
            clip_shapefile=config.get('clip_shapefile')
        )
        results.append(result)
    
    # Summary
    successful = sum(1 for r in results if r['status'] == 'success')
    failed = len(results) - successful
    
    return {
        'status': 'success' if failed == 0 else 'partial',
        'total_files': len(input_files),
        'successful': successful,
        'failed': failed,
        'results': results,
        'output_dir': output_dir
    }


def analyze_qa(qa_path: str) -> Dict:
    """
    Analyze QA band and return formatted report.
    
    Args:
        qa_path: Path to QA raster
        
    Returns:
        Analysis result dictionary
    """
    if not os.path.exists(qa_path):
        return {
            'status': 'error',
            'message': f'File not found: {qa_path}'
        }
    
    analysis = analyze_qa_band(qa_path)
    report = format_qa_analysis(analysis)
    
    return {
        'status': 'success',
        'analysis': analysis,
        'report': report
    }


def main():
    """Command line interface."""
    parser = argparse.ArgumentParser(description='Raster Preprocessor')
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Analyze command
    analyze_parser = subparsers.add_parser('analyze', help='Analyze QA band')
    analyze_parser.add_argument('qa_file', type=str, help='Path to QA raster file')
    
    # Process command
    process_parser = subparsers.add_parser('process', help='Process raster files')
    process_parser.add_argument('--config', type=str, help='Path to config JSON file')
    process_parser.add_argument('--input', type=str, help='Input file pattern')
    process_parser.add_argument('--output', type=str, help='Output directory')
    process_parser.add_argument('--qa', type=str, help='QA file pattern')
    process_parser.add_argument('--filter', type=str, help='QA filter condition')
    process_parser.add_argument('--crs', type=int, help='Target CRS EPSG code')
    process_parser.add_argument('--clip', type=str, help='Clipping shapefile')
    
    args = parser.parse_args()
    
    if args.command == 'analyze':
        result = analyze_qa(args.qa_file)
        if result['status'] == 'success':
            print(result['report'])
        else:
            print(f"Error: {result['message']}")
    
    elif args.command == 'process':
        if args.config:
            with open(args.config, 'r') as f:
                config = json.load(f)
        else:
            config = {
                'input_files': args.input,
                'output_dir': args.output,
                'qa_files': args.qa,
                'qa_filter': args.filter,
                'target_crs': args.crs,
                'clip_shapefile': args.clip
            }
        result = preprocess(config)
        print(json.dumps(result, indent=2))
    
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
