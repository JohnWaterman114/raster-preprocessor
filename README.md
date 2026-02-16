# Raster Preprocessor

A universal preprocessing tool for geospatial raster data with quality filtering, projection transformation, and area clipping.

## Quick Start

```bash
# Analyze QA band
python preprocessor.py analyze "path/to/qa_file.tif"

# Process files
python preprocessor.py process --input "*.tif" --output "./output" --filter "value in [0,1]" --crs 32750
```

## Workflow

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           USER PROVIDES FILES                               │
│              (Data file + optional QA file + optional Shapefile)            │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  STEP 1: ANALYZE QA BAND                                                    │
│  ─────────────────────────────────────────────────────────────────────────  │
│  Command: python preprocessor.py analyze <qa_file>                          │
│                                                                             │
│  Output:                                                                    │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │ QA BAND ANALYSIS REPORT                                              │   │
│  │ ───────────────────────────────────────────────────────────────────  │   │
│  │ File: MOD13A1_20150728_pixel_reliability.tif                        │   │
│  │ QA Type: MODIS Vegetation Index                                      │   │
│  │ Total Pixels: 5,760,000                                              │   │
│  │                                                                      │   │
│  │ Value    Count      Percent   Description                            │   │
│  │ ─────    ──────     ───────   ───────────                            │   │
│  │ -1       3,729,229   64.74%   No Data (ocean, outside coverage)     │   │
│  │  0         989,623   17.18%   Good Data - use with confidence       │   │
│  │  1         704,161   12.23%   Marginal Data - useful but check      │   │
│  │  3         336,987    5.85%   Cloudy                                │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  STEP 2: ASK USER - QA SELECTION                                            │
│  ─────────────────────────────────────────────────────────────────────────  │
│  Assistant asks: "Which QA values do you want to KEEP?"                     │
│                                                                             │
│  Options:                                                                   │
│    [0]     → Good data only (recommended)                                   │
│    [0,1]   → Good + Marginal data                                          │
│    [0,1,2] → Good + Marginal + Snow/Ice                                    │
│    Custom  → Enter specific values                                          │
│                                                                             │
│  User responds: e.g., "[0,1]"                                               │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  STEP 3: ASK USER - CLIPPING AREA                                           │
│  ─────────────────────────────────────────────────────────────────────────  │
│  Assistant asks: "Do you want to clip the data to a specific area?"         │
│                                                                             │
│  Options:                                                                   │
│    1. Provide a shapefile path → User: "D:\data\roi.shp"                   │
│    2. Enter bounding box → User: "114.4, -10.1, 119.6, -7.2"               │
│    3. Skip clipping → User: "Skip"                                         │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  STEP 4: ASK USER - PROJECTION TRANSFORM                                    │
│  ─────────────────────────────────────────────────────────────────────────  │
│  Assistant asks: "Do you want to transform the projection?"                 │
│                                                                             │
│  Options:                                                                   │
│    1. EPSG:32750 - UTM Zone 50S (recommended for Indonesia)                 │
│    2. EPSG:4326 - WGS84 (geographic coordinates)                            │
│    3. Custom EPSG code                                                      │
│    4. Keep original CRS                                                     │
│                                                                             │
│  User responds: e.g., "1" or "EPSG:32750"                                   │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  STEP 5: EXECUTE PROCESSING                                                 │
│  ─────────────────────────────────────────────────────────────────────────  │
│  Command:                                                                   │
│  python preprocessor.py process \                                           │
│    --input "D:\ndvi\tif\*NDVI.tif" \                                        │
│    --output "D:\ndvi\processed" \                                           │
│    --qa "D:\ndvi\tif\*pixel_reliability.tif" \                              │
│    --filter "value in [0,1]" \                                              │
│    --crs 32750 \                                                            │
│    --clip "D:\data\roi.shp"                                                 │
│                                                                             │
│  Processing: [████████████████████████████████████] 100% | 15/15 files      │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│  OUTPUT: PROCESSED GEOTIFF FILES                                            │
│  ─────────────────────────────────────────────────────────────────────────  │
│  Output directory: D:\ndvi\processed\                                       │
│                                                                             │
│  Files:                                                                     │
│    - MOD13A1_20150728_NDVI_filtered_reprojected_clipped.tif                 │
│    - MOD13A1_20150813_NDVI_filtered_reprojected_clipped.tif                 │
│                                                                             │
│  Report:                                                                    │
│    - Total files processed: 15                                              │
│    - Pixels filtered out: 4,066,216 (70.5%)                                 │
│    - Output CRS: EPSG:32750 (UTM Zone 50S)                                  │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Features

| Feature | Description |
|---------|-------------|
| **Quality Filtering** | Filter pixels based on QA bands (auto-extract legend from metadata) |
| **Projection Transform** | Convert between coordinate systems (Sinusoidal → UTM/WGS84) |
| **Area Clipping** | Clip to shapefile or bounding box |

## Installation

```bash
pip install rasterio geopandas numpy tqdm
```

## Command Reference

### Analyze QA Band

```bash
python preprocessor.py analyze <qa_file>
```

### Process Files

```bash
python preprocessor.py process \
  --input "input/*.tif" \
  --output "output/" \
  --qa "qa/*.tif" \
  --filter "value in [0,1]" \
  --crs 32750 \
  --clip "shapefile.shp"
```

### Filter Syntax

| Filter | Meaning |
|--------|---------|
| `value in [0]` | Keep QA = 0 only |
| `value in [0,1]` | Keep QA = 0 or 1 |
| `value < 2` | Keep QA < 2 |

## Supported Data

Works with any raster data containing QA metadata. Tested with:
- MODIS NDVI (MOD13Q1/MYD13Q1)
- MODIS LST (MOD11A1)
- Landsat Collection 2

**Note:** All QA legend information is extracted from file metadata. No hardcoded values.

## License

MIT License
