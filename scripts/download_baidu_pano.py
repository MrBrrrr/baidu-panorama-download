"""
百度地图全景照片下载器
用法: python download_baidu_pano.py <panoid> [--heading=248.23] [--pitch=3.42] [--output=桌面/百度全景照片]

示例:
  python download_baidu_pano.py 09025200121709021009420126Q
  python download_baidu_pano.py 09025200121709021009420126Q --heading=248.23 --pitch=3.42
"""

import os
import sys
import struct
import json
import urllib.request
import time
import argparse
import math

try:
    import piexif
    from fractions import Fraction
except ImportError:
    print("Installing piexif for EXIF metadata support...")
    os.system(f'"{sys.executable}" -m pip install piexif')
    import piexif
    from fractions import Fraction

try:
    from bd09convertor import convertMC2LL
except ImportError:
    print("Installing bd09convertor for Baidu Mercator conversion...")
    os.system(f'"{sys.executable}" -m pip install bd09convertor')
    from bd09convertor import convertMC2LL

# ======================= Coordinate Conversion (BD09LL -> WGS84) =======================
x_pi = 3.14159265358979324 * 3000.0 / 180.0
pi = 3.1415926535897932384626
a = 6378245.0
ee = 0.00669342162296594323

def out_of_china(lng, lat):
    return not (lng > 73.66 and lng < 135.05 and lat > 3.86 and lat < 53.55)

def transformlat(lng, lat):
    ret = -100.0 + 2.0 * lng + 3.0 * lat + 0.2 * lat * lat + 0.1 * lng * lat + 0.2 * math.sqrt(abs(lng))
    ret += (20.0 * math.sin(6.0 * lng * pi) + 20.0 * math.sin(2.0 * lng * pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(lat * pi) + 40.0 * math.sin(lat / 3.0 * pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(lat / 12.0 * pi) + 320 * math.sin(lat * pi / 30.0)) * 2.0 / 3.0
    return ret

def transformlng(lng, lat):
    ret = 300.0 + lng + 2.0 * lat + 0.1 * lng * lng + 0.1 * lng * lat + 0.1 * math.sqrt(abs(lng))
    ret += (20.0 * math.sin(6.0 * lng * pi) + 20.0 * math.sin(2.0 * lng * pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(lng * pi) + 40.0 * math.sin(lng / 3.0 * pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(lng / 12.0 * pi) + 300.0 * math.sin(lng / 30.0 * pi)) * 2.0 / 3.0
    return ret

def gcj02_to_wgs84(lng, lat):
    if out_of_china(lng, lat):
        return lng, lat
    dlat = transformlat(lng - 105.0, lat - 35.0)
    dlng = transformlng(lng - 105.0, lat - 35.0)
    radlat = lat / 180.0 * pi
    magic = math.sin(radlat)
    magic = 1 - ee * magic * magic
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((a * (1 - ee)) / (magic * sqrtmagic) * pi)
    dlng = (dlng * 180.0) / (a / sqrtmagic * math.cos(radlat) * pi)
    mglat = lat + dlat
    mglng = lng + dlng
    return lng * 2 - mglng, lat * 2 - mglat

def bd09_to_gcj02(bd_lon, bd_lat):
    x = bd_lon - 0.0065
    y = bd_lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * x_pi)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * x_pi)
    gg_lng = z * math.cos(theta)
    gg_lat = z * math.sin(theta)
    return gg_lng, gg_lat

def bd09mc_to_wgs84(bd_x, bd_y):
    # 1. Use bd09convertor for accurate BD09MC to BD09LL (handles Baidu skew)
    bd_lng, bd_lat = convertMC2LL(bd_x, bd_y)
    # 2. BD09LL to GCJ02
    gcj_lng, gcj_lat = bd09_to_gcj02(bd_lng, bd_lat)
    # 3. GCJ02 to WGS84
    return gcj02_to_wgs84(gcj_lng, gcj_lat)
# =======================================================================================

def get_pano_metadata(pano_id):
    """获取全景图元数据"""
    url = f"https://mapsv0.bdimg.com/?qt=sdata&sid={pano_id}"
    req = urllib.request.Request(url, headers={
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Referer': 'https://map.baidu.com/'
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode('utf-8'))


def find_best_level(metadata):
    """从元数据中找到最高分辨率级别"""
    content = metadata.get('content', [{}])[0]
    layers = content.get('ImgLayer', [])
    if not layers:
        raise ValueError("No image layers found in metadata")
    best = max(layers, key=lambda x: x['ImgLevel'])
    return best['ImgLevel'], best['BlockX'], best['BlockY']


def download_tiles(pano_id, level, cols, rows, tiles_dir):
    """下载所有瓦片 (z = ImgLevel + 1, pos 0-indexed)"""
    z = level + 1  # 关键: z = ImgLevel + 1
    os.makedirs(tiles_dir, exist_ok=True)

    total = cols * rows
    count = 0
    success = 0

    for row in range(rows):
        for col in range(cols):
            count += 1
            filename = f"tile_{row}_{col}.jpg"
            filepath = os.path.join(tiles_dir, filename)

            if os.path.exists(filepath) and os.path.getsize(filepath) > 100:
                print(f"[{count}/{total}] Already exists: {filename}")
                success += 1
                continue

            url = f"https://mapsv0.bdimg.com/?qt=pdata&sid={pano_id}&pos={row}_{col}&z={z}"
            print(f"[{count}/{total}] Downloading {filename} (z={z}, pos={row}_{col})...")

            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    'Referer': 'https://map.baidu.com/'
                })
                with urllib.request.urlopen(req, timeout=30) as response:
                    data = response.read()
                    if len(data) > 100:
                        with open(filepath, 'wb') as f:
                            f.write(data)
                        print(f"  -> Saved ({len(data)} bytes)")
                        success += 1
                    else:
                        print(f"  -> Empty response, skipped")
            except Exception as e:
                print(f"  -> Error: {e}")

            time.sleep(0.3)

    print(f"\nDownload: {success}/{total} succeeded")
    return success == total


def stitch_tiles(cols, rows, tiles_dir, output_path):
    """拼接瓦片为全景图"""
    try:
        from PIL import Image
    except ImportError:
        print("Installing Pillow...")
        os.system(f'"{sys.executable}" -m pip install Pillow')
        from PIL import Image

    first_tile = None
    for row in range(rows):
        for col in range(cols):
            p = os.path.join(tiles_dir, f"tile_{row}_{col}.jpg")
            if os.path.exists(p) and os.path.getsize(p) > 100:
                first_tile = Image.open(p)
                break
        if first_tile:
            break

    if not first_tile:
        raise RuntimeError("No valid tiles found")

    tw, th = first_tile.size
    panorama = Image.new('RGB', (tw * cols, th * rows))

    for row in range(rows):
        for col in range(cols):
            p = os.path.join(tiles_dir, f"tile_{row}_{col}.jpg")
            if os.path.exists(p) and os.path.getsize(p) > 100:
                tile = Image.open(p)
                panorama.paste(tile, (col * tw, row * th))

    panorama.save(output_path, 'JPEG', quality=95)
    w, h = panorama.size
    print(f"Panorama saved: {output_path} ({w}x{h})")
    return w, h


def _to_deg(value, loc):
    if value < 0:
        loc_value = loc[0]
    elif value > 0:
        loc_value = loc[1]
    else:
        loc_value = ""
    abs_value = abs(value)
    deg = int(abs_value)
    t1 = (abs_value - deg) * 60
    min_val = int(t1)
    sec_val = round((t1 - min_val) * 60, 5)
    return (deg, min_val, sec_val, loc_value)

def _change_to_rational(number):
    f = Fraction(str(number)).limit_denominator(100000)
    return (f.numerator, f.denominator)

def inject_exif_gps(file_name, lat, lng, date_str):
    """注入 EXIF 经纬度与拍摄日期元信息"""
    try:
        exif_dict = piexif.load(file_name)
    except Exception:
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
    
    lat_deg = _to_deg(lat, ["S", "N"])
    lng_deg = _to_deg(lng, ["W", "E"])
    
    exif_lat = (_change_to_rational(lat_deg[0]), _change_to_rational(lat_deg[1]), _change_to_rational(lat_deg[2]))
    exif_lng = (_change_to_rational(lng_deg[0]), _change_to_rational(lng_deg[1]), _change_to_rational(lng_deg[2]))

    gps_ifd = {
        piexif.GPSIFD.GPSVersionID: (2, 0, 0, 0),
        piexif.GPSIFD.GPSLatitudeRef: lat_deg[3].encode('ascii'),
        piexif.GPSIFD.GPSLatitude: exif_lat,
        piexif.GPSIFD.GPSLongitudeRef: lng_deg[3].encode('ascii'),
        piexif.GPSIFD.GPSLongitude: exif_lng,
    }
    
    exif_dict["GPS"] = gps_ifd
    
    if date_str and len(date_str) >= 8:
        date_format = f"{date_str[:4]}:{date_str[4:6]}:{date_str[6:8]} 12:00:00"
        exif_dict["Exif"][piexif.ExifIFD.DateTimeOriginal] = date_format.encode('ascii')
        exif_dict["0th"][piexif.ImageIFD.DateTime] = date_format.encode('ascii')
        
    exif_bytes = piexif.dump(exif_dict)
    piexif.insert(exif_bytes, file_name)
    print(f"EXIF metadata injected: GPS({lng:.6f}, {lat:.6f}), Date({date_str})")


def inject_xmp(jpeg_path, width, height, heading=0.0, pitch=0.0):
    """注入 Google Photo Sphere XMP 元数据"""
    xmp = f'''<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
    <rdf:Description rdf:about=""
      xmlns:GPano="http://ns.google.com/photos/1.0/panorama/"
      GPano:ProjectionType="equirectangular"
      GPano:UsePanoramaViewer="True"
      GPano:FullPanoWidthPixels="{width}"
      GPano:FullPanoHeightPixels="{height}"
      GPano:CroppedAreaImageWidthPixels="{width}"
      GPano:CroppedAreaImageHeightPixels="{height}"
      GPano:CroppedAreaLeftPixels="0"
      GPano:CroppedAreaTopPixels="0"
      GPano:PoseHeadingDegrees="{heading}"
      GPano:PosePitchDegrees="{pitch}"
      GPano:InitialViewHeadingDegrees="{heading}"
      GPano:InitialViewPitchDegrees="{pitch}"
      GPano:InitialHorizontalFOVDegrees="75.0"
      GPano:StitchingSoftware="BaiduPanoDownloader"/>
  </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>'''

    xmp_bytes = xmp.encode('utf-8')
    xmp_header = b'http://ns.adobe.com/xap/1.0/\x00'
    xmp_payload = xmp_header + xmp_bytes
    segment_length = len(xmp_payload) + 2
    app1_segment = b'\xFF\xE1' + struct.pack('>H', segment_length) + xmp_payload

    with open(jpeg_path, 'rb') as f:
        jpeg_data = f.read()

    if jpeg_data[:2] != b'\xFF\xD8':
        raise ValueError("Not a valid JPEG file")

    # Remove existing XMP
    cleaned = _remove_xmp(jpeg_data)
    new_data = cleaned[:2] + app1_segment + cleaned[2:]

    with open(jpeg_path, 'wb') as f:
        f.write(new_data)

    print(f"XMP 360 metadata injected ({len(xmp_bytes)} bytes)")


def _remove_xmp(data):
    """移除已有的 XMP APP1 段"""
    result = data[:2]
    i = 2
    xmp_ns = b'http://ns.adobe.com/xap/1.0/'
    while i < len(data) - 1:
        if data[i] != 0xFF:
            result += data[i:]
            break
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):
            result += data[i:]
            break
        if marker in (0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0x01):
            result += data[i:i + 2]
            i += 2
            continue
        seg_len = struct.unpack('>H', data[i + 2:i + 4])[0]
        segment = data[i:i + 2 + seg_len]
        if not (marker == 0xE1 and xmp_ns in segment):
            result += segment
        i += 2 + seg_len
    return result


def main():
    parser = argparse.ArgumentParser(description="Download Baidu Maps 360 panorama")
    parser.add_argument("panoid", help="Baidu panorama ID (from URL pid= or panoid= parameter)")
    parser.add_argument("--heading", type=float, default=0.0, help="Initial heading degrees (from URL)")
    parser.add_argument("--pitch", type=float, default=0.0, help="Initial pitch degrees (from URL)")
    parser.add_argument("--output", default=None, help="Output directory (default: Desktop/baidu_panorama)")
    args = parser.parse_args()

    output_dir = args.output or os.path.join(os.path.expanduser("~"), "Desktop", "baidu_panorama")
    tiles_dir = os.path.join(output_dir, f"tiles_{args.panoid}")

    print("=" * 60)
    print("Baidu Maps Panorama Downloader")
    print(f"Pano ID: {args.panoid}")
    print("=" * 60)

    # Step 1: Get metadata
    print("\n[1/4] Fetching metadata...")
    meta = get_pano_metadata(args.panoid)
    content = meta.get('content', [{}])[0]
    
    rname = content.get('Rname', 'Unknown')
    date_str = content.get('Date', '')
    x = content.get('X')
    y = content.get('Y')
    if not x or not y:
        x, y = content.get('RX'), content.get('RY')
        
    print(f"  Location: {rname}")
    print(f"  Date: {date_str}")
    
    wgs_lng, wgs_lat = None, None
    if x and y:
        bd_x, bd_y = float(x) / 100.0, float(y) / 100.0
        # Use bd09mc_to_wgs84 which combines bd09convertor and standard math
        wgs_lng, wgs_lat = bd09mc_to_wgs84(bd_x, bd_y)
        print(f"  Coordinates: {wgs_lng:.6f}, {wgs_lat:.6f} (WGS84)")

    # Build output filename: 日期_地点_纬度_经度
    if wgs_lng and wgs_lat:
        safe_rname = rname.replace('/', '_').replace('\\', '_').replace(':', '_')
        output_file = os.path.join(output_dir, f"{date_str}_{safe_rname}_{wgs_lat:.4f}_{wgs_lng:.4f}.jpg")
    else:
        output_file = os.path.join(output_dir, f"panorama_{args.panoid}.jpg")

    # Step 2: Find best level
    print("\n[2/4] Finding best resolution...")
    level, cols, rows = find_best_level(meta)
    z = level + 1
    print(f"  Level {level}: {cols}x{rows} tiles, z={z}")
    print(f"  Resolution: {cols * 512}x{rows * 512}")

    # Step 3: Download
    print("\n[3/4] Downloading tiles...")
    download_tiles(args.panoid, level, cols, rows, tiles_dir)

    # Step 4: Stitch
    print("\n[4/4] Stitching & injecting metadata...")
    w, h = stitch_tiles(cols, rows, tiles_dir, output_file)
    
    # Inject EXIF (First, as it uses piexif which rewrites APP1)
    if wgs_lng and wgs_lat:
        inject_exif_gps(output_file, wgs_lat, wgs_lng, date_str)

    # Inject XMP (Second, as it inserts custom APP1 tag safely)
    heading = args.heading or content.get('Heading', 0.0)
    pitch = args.pitch
    inject_xmp(output_file, w, h, heading, pitch)

    # Cleanup temporary tiles
    import shutil
    try:
        shutil.rmtree(tiles_dir)
        print("\nTemporary tiles cleaned up.")
    except Exception as e:
        print(f"\nFailed to clean up tiles: {e}")

    print("\nDone!")
    print(f"Output: {output_file}")


if __name__ == '__main__':
    main()
