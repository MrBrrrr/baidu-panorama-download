---
name: baidu-panorama-download
description: 下载百度地图街景全景照片并注入360°元数据。从百度地图URL或全景ID下载最高分辨率全景瓦片，拼接为等距柱状投影全景图，并注入Google Photo Sphere XMP元数据以支持360°交互浏览。
---

# 百度全景照片下载工作流

## 概述

从百度地图街景中下载全景照片，拼接为完整的等距柱状投影（equirectangular）全景图，并注入 XMP 元数据使照片查看器识别为 360° 全景。

> [!TIP]
> **已有现成脚本，直接运行即可完成全部步骤（下载+拼接+坐标转换+EXIF+XMP）：**
> ```
> python scripts/download_baidu_pano.py <panoid> [--heading=234.42] [--pitch=5.05] [--output=...]
> ```
> 脚本位于本 skill 的 `scripts/download_baidu_pano.py`。
>
> | 参数 | 必填 | 说明 | 示例 |
> |------|------|------|------|
> | `panoid` | 是 | 全景 ID，从 URL 的 `panoid=` 或 `pid=` 提取 | `09025200121708231110263366Q` |
> | `--heading` | 否 | 初始朝向角度，从 URL 的 `heading=` 提取，默认 0 | `234.42` |
> | `--pitch` | 否 | 初始俯仰角度，从 URL 的 `pitch=` 提取，默认 0 | `5.05` |
> | `--output` | 否 | 输出目录，默认 `~/Desktop/baidu_panorama/` | `D:/照片` |
>
> 输出文件名为 `{日期}_{地点}_{纬度}_{经度}.jpg`，如 `20170823_清泰街_30.2491_120.1808.jpg`。以下文档是各步骤的详细说明，供调试或自定义时参考。

## 工作流程

### Step 1: 从百度地图 URL 提取全景 ID（panoid）

百度地图街景 URL 中包含 `pid` 或 `panoid` 参数，同时 URL 中的 `heading` 和 `pitch` 是用户当前视角（应用于全景初始朝向）：

```
https://map.baidu.com/...#panoid=09025200121708231110263366Q&panotype=street&heading=234.42&pitch=5.05...
```

提取 `panoid`（也叫 `pid`）值，如：`09025200121708231110263366Q`；同时提取 `heading` 和 `pitch` 作为全景初始视角。

> [!NOTE]
> URL 中的 `heading` 是用户当前视角朝向；API 返回的 `Heading` 是道路方向。全景初始视角应使用 URL 中的 `heading`。


### Step 2: 获取全景元数据

**API 端点：**

```
https://mapsv0.bdimg.com/?qt=sdata&sid={panoid}
```

**返回 JSON 关键字段：**

```json
{
  "content": [{
    "ID": "09025200121708231110263366Q",
    "Date": "20170823",
    "Heading": 289.67,
    "Rname": "清泰街",
    "ImgLayer": [
      {"BlockX": 2,  "BlockY": 1, "ImgFormat": "jpg", "ImgLevel": 1},
      {"BlockX": 4,  "BlockY": 2, "ImgFormat": "jpg", "ImgLevel": 2},
      {"BlockX": 8,  "BlockY": 4, "ImgFormat": "jpg", "ImgLevel": 3},
      {"BlockX": 16, "BlockY": 8, "ImgFormat": "jpg", "ImgLevel": 4}
    ]
  }]
}
```

- `ImgLayer`: 瓦片分辨率级别列表
- `BlockX`: 每行的瓦片列数
- `BlockY`: 瓦片行数
- `ImgLevel`: 分辨率级别编号（越大分辨率越高）
- 最高级别通常是 Level 4（16×8 = 128 个瓦片，每个 512×512，总分辨率 8192×4096）

### Step 3: 下载全景瓦片

**API 端点：**

```
https://mapsv0.bdimg.com/?qt=pdata&sid={panoid}&pos={row}_{col}&z={z}
```

> [!CAUTION]
> ### 关键参数陷阱（必读！）
>
> **1. `z` 参数 ≠ ImgLevel，而是 `z = ImgLevel + 1`**
>
> | ImgLevel | BlockX×BlockY | 正确的 z 值 |
> |----------|--------------|-------------|
> | 1        | 2×1          | **2**       |
> | 2        | 4×2          | **3**       |
> | 3        | 8×4          | **4**       |
> | 4        | 16×8         | **5**       |
>
> 如果你使用 `z=4` 想获取 Level 4 的瓦片，实际上只会得到 Level 3 的瓦片！**要获取最高分辨率，必须使用 `z=5`。**
>
> **2. `pos` 参数使用 0-indexed**
>
> - 格式：`pos=row_col`，行和列都从 **0** 开始
> - Level 4（z=5）：`pos=0_0` 到 `pos=7_15`
> - Level 3（z=4）：`pos=0_0` 到 `pos=3_7`
>
> **使用 1-indexed 会导致部分瓦片 404，因为 1-indexed 的范围恰好与低一级分辨率的范围重叠，会产生"大分辨率叠小分辨率"的错误结果。**

**请求头要求：**

```python
headers = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Referer': 'https://map.baidu.com/'
}
```

**下载逻辑（Python）：**

```python
import urllib.request, time, os

PANO_ID = "09025200121708231110263366Q"
Z = 5        # ImgLevel 4 的 z 值
ROWS = 8     # BlockY
COLS = 16    # BlockX

for row in range(ROWS):
    for col in range(COLS):
        url = f"https://mapsv0.bdimg.com/?qt=pdata&sid={PANO_ID}&pos={row}_{col}&z={Z}"
        req = urllib.request.Request(url, headers={
            'User-Agent': 'Mozilla/5.0 ...', 
            'Referer': 'https://map.baidu.com/'
        })
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
            with open(f"tile_{row}_{col}.jpg", 'wb') as f:
                f.write(data)
        time.sleep(0.3)  # 请求间隔，避免被限速
```

### Step 4: 拼接瓦片

使用 Pillow 将所有瓦片拼接为完整全景图：

```python
from PIL import Image

TILE_SIZE = 512  # 每个瓦片 512×512
panorama = Image.new('RGB', (COLS * TILE_SIZE, ROWS * TILE_SIZE))

for row in range(ROWS):
    for col in range(COLS):
        tile = Image.open(f"tile_{row}_{col}.jpg")
        panorama.paste(tile, (col * TILE_SIZE, row * TILE_SIZE))

panorama.save("panorama.jpg", 'JPEG', quality=95)
```

### Step 5: 注入 360° XMP 元数据

为了让照片查看器（Windows 照片、Google 相册、Facebook 等）识别为 360° 全景，需要在 JPEG 中注入 **Google Photo Sphere XMP 元数据**。

**XMP 数据模板：**

```xml
<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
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
<?xpacket end="w"?>
```

**注入方式：** 将 XMP 数据作为 JPEG APP1 段写入文件头部。需要在 SOI 后插入 APP1 XMP 段，同时移除已有的 XMP 段以避免重复；APP1 EXIF 段（piexif 写入的）不受影响。

```python
import struct

xmp_bytes = xmp_string.encode('utf-8')
xmp_header = b'http://ns.adobe.com/xap/1.0/\x00'
xmp_payload = xmp_header + xmp_bytes
segment_length = len(xmp_payload) + 2
app1_segment = b'\xFF\xE1' + struct.pack('>H', segment_length) + xmp_payload

def _remove_xmp(data):
    """移除已有的 XMP APP1 段（不删除 EXIF APP1）"""
    result = data[:2]
    i = 2
    xmp_ns = b'http://ns.adobe.com/xap/1.0/'
    while i < len(data) - 1:
        if data[i] != 0xFF:
            result += data[i:]
            break
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):  # EOI, SOS — 数据段结束
            result += data[i:]
            break
        if marker in (0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0x01):
            result += data[i:i + 2]  # 无长度段的标记
            i += 2
            continue
        seg_len = struct.unpack('>H', data[i + 2:i + 4])[0]
        segment = data[i:i + 2 + seg_len]
        if not (marker == 0xE1 and xmp_ns in segment):
            result += segment
        i += 2 + seg_len
    return result

# 读取 JPEG，移除已有 XMP，插入新的 XMP APP1 段
with open("panorama.jpg", 'rb') as f:
    jpeg_data = f.read()

cleaned = _remove_xmp(jpeg_data)
new_data = cleaned[:2] + app1_segment + cleaned[2:]

with open("panorama.jpg", 'wb') as f:
    f.write(new_data)
```

> [!IMPORTANT]
> **关键 XMP 标签说明：**
> - `ProjectionType="equirectangular"` — 必须设置，告诉查看器这是等距柱状投影
> - `UsePanoramaViewer="True"` — 启用全景查看模式
> - `FullPanoWidthPixels` / `FullPanoHeightPixels` — 全景图完整尺寸
> - `CroppedAreaImage*` — 裁剪区域，通常与完整尺寸相同
> - `PoseHeadingDegrees` — 初始朝向角度（可从百度地图 URL 的 heading 参数获取）
> - `PosePitchDegrees` — 初始俯仰角度（可从 URL 的 pitch 参数获取）

### Step 6: 注入 EXIF 经纬度与拍摄日期

除了 360° 全景浏览用的 XMP 数据外，照片通常还需要包含拍摄时的 GPS 坐标和时间信息（EXIF），以便在照片软件中准确定位。

**实现思路：**
1. 获取 API 返回值中的 `RX` 和 `RY`（或 `X` 和 `Y`）字段，以及 `Date` 字段。
2. 百度的坐标使用的是 BD09MC（百度墨卡托坐标系）。请注意：**百度的墨卡托并非标准的 Web Mercator，不能用常规的球面墨卡托反解公式，否则会有极大的偏差（纬度可偏差十几公里）**。
3. 必须依赖第三方算法库 `bd09convertor`（`pip install bd09convertor`），通过分段多项式拟合，才能将真正的 BD09MC 精准还原为 WGS84（标准 GPS 坐标系）。
   - 转换过程：`BD09MC -> BD09LL (百度经纬度) -> GCJ02 (国测局坐标) -> WGS84`。
   - **关键：API 返回的 `RX`/`RY` 是放大 100 倍的整数，必须先除以 100 再传入 `convertMC2LL`，否则结果完全错误。**
4. 利用 `piexif` 库（`pip install piexif`），把 WGS84 的经纬度和格式化后的日期注入到 JPEG 的 EXIF 标签中。

**完整坐标转换代码：**

```python
import math
from bd09convertor import convertMC2LL

x_pi = math.pi * 3000.0 / 180.0
pi = math.pi
a = 6378245.0       # 克拉索夫斯基椭球长半轴
ee = 0.00669342162296594323  # 椭球第一偏心率平方

def _transformlat(lng, lat):
    ret = -100.0 + 2.0 * lng + 3.0 * lat + 0.2 * lat * lat + 0.1 * lng * lat + 0.2 * math.sqrt(abs(lng))
    ret += (20.0 * math.sin(6.0 * lng * pi) + 20.0 * math.sin(2.0 * lng * pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(lat * pi) + 40.0 * math.sin(lat / 3.0 * pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(lat / 12.0 * pi) + 320 * math.sin(lat * pi / 30.0)) * 2.0 / 3.0
    return ret

def _transformlng(lng, lat):
    ret = 300.0 + lng + 2.0 * lat + 0.1 * lng * lng + 0.1 * lng * lat + 0.1 * math.sqrt(abs(lng))
    ret += (20.0 * math.sin(6.0 * lng * pi) + 20.0 * math.sin(2.0 * lng * pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(lng * pi) + 40.0 * math.sin(lng / 3.0 * pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(lng / 12.0 * pi) + 300.0 * math.sin(lng / 30.0 * pi)) * 2.0 / 3.0
    return ret

def bd09_to_gcj02(bd_lng, bd_lat):
    """BD09LL（百度经纬度）→ GCJ02（国测局坐标）"""
    x = bd_lng - 0.0065
    y = bd_lat - 0.006
    z = math.sqrt(x * x + y * y) - 0.00002 * math.sin(y * x_pi)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * x_pi)
    return (z * math.cos(theta), z * math.sin(theta))

def gcj02_to_wgs84(lng, lat):
    """GCJ02（国测局坐标）→ WGS84（GPS 坐标，反向迭代）"""
    dlat = _transformlat(lng - 105.0, lat - 35.0)
    dlng = _transformlng(lng - 105.0, lat - 35.0)
    radlat = lat / 180.0 * pi
    magic = 1 - ee * math.sin(radlat) * math.sin(radlat)
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((a * (1 - ee)) / (magic * sqrtmagic) * pi)
    dlng = (dlng * 180.0) / (a / sqrtmagic * math.cos(radlat) * pi)
    mglat = lat + dlat
    mglng = lng + dlng
    return (lng * 2 - mglng, lat * 2 - mglat)

def bd09mc_to_wgs84(bd_x, bd_y):
    """BD09MC（百度墨卡托）→ WGS84（GPS 坐标）"""
    # 第一步：BD09MC → BD09LL（使用 bd09convertor 的分段多项式拟合）
    bd_lng, bd_lat = convertMC2LL(bd_x, bd_y)
    # 第二步：BD09LL → GCJ02
    gcj_lng, gcj_lat = bd09_to_gcj02(bd_lng, bd_lat)
    # 第三步：GCJ02 → WGS84
    return gcj02_to_wgs84(gcj_lng, gcj_lat)

# 使用示例：API 返回的 RX/RY 必须先除以 100
rx, ry = 1337985697, 351430457  # API 原始值
wgs_lng, wgs_lat = bd09mc_to_wgs84(rx / 100.0, ry / 100.0)
print(f"WGS84: {wgs_lng:.6f}, {wgs_lat:.6f}")
```

> [!NOTE]
> **必须先注入 EXIF，再注入 XMP。** `piexif.insert()` 不会保留已存在的手动 APP1 XMP 段（piexif 只管理它自己的 APP1 EXIF 段）。先 EXIF 后 XMP 可确保两者并存。XMP 注入代码中的 `_remove_xmp()` 只删除旧的 XMP 段，不影响 piexif 写入的 EXIF 段。

## 完整参数参考

### 元数据 API

| 参数 | 说明 | 示例 |
|------|------|------|
| `qt` | 查询类型 | `sdata` |
| `sid` | 全景 ID | `09025200121708231110263366Q` |

### 瓦片下载 API

| 参数 | 说明 | 示例 |
|------|------|------|
| `qt` | 查询类型 | `pdata` |
| `sid` | 全景 ID | `09025200121708231110263366Q` |
| `pos` | 瓦片位置（0-indexed, `row_col`） | `0_0`, `7_15` |
| `z` | 缩放级别（= ImgLevel + 1） | `5`（最高） |

### 各级别分辨率

| ImgLevel | z 值 | 瓦片数 (列×行) | 总分辨率 |
|----------|------|----------------|----------|
| 1 | 2 | 2×1 = 2 | 1024×512 |
| 2 | 3 | 4×2 = 8 | 2048×1024 |
| 3 | 4 | 8×4 = 32 | 4096×2048 |
| 4 | 5 | 16×8 = 128 | 8192×4096 |

## 注意事项

1. **请求频率**：每个请求之间建议间隔 0.3 秒，避免被服务器限速
2. **缓存冲突**：如果之前用错误参数下载过瓦片，必须先**清除旧瓦片**再重新下载，否则会因文件名重叠导致新旧瓦片混用
3. **依赖**：需要三个 Python 库：
   - `Pillow` — 图片拼接（`pip install Pillow`）
   - `piexif` — EXIF 元数据注入（`pip install piexif`）
   - `bd09convertor` — 百度墨卡托坐标转换（`pip install bd09convertor`）
4. **输出目录**：默认保存到桌面的 `baidu_panorama` 文件夹
5. **Windows 注意**：Windows 下可用的 Python 命令是 `python`（不是 `python3`，`python3` 在 Windows 上通常指向 Microsoft Store 的占位 stub 无法使用）
