# Baidu Panorama Downloader

下载百度地图街景全景照片，拼接为等距柱状投影全景图，注入 360° XMP 元数据和 EXIF GPS 坐标，可直接在 Windows 照片、Google 相册等软件中交互浏览。

## 快速开始

```bash
pip install Pillow piexif bd09convertor
python scripts/download_baidu_pano.py <panoid> --heading=234.42 --pitch=5.05
```

## 参数

| 参数 | 必填 | 说明 |
|------|------|------|
| `panoid` | 是 | 全景 ID，从百度地图 URL 的 `panoid=` 提取 |
| `--heading` | 否 | 初始朝向角度（从 URL 获取），默认 0 |
| `--pitch` | 否 | 初始俯仰角度（从 URL 获取），默认 0 |
| `--output` | 否 | 输出目录，默认 `~/Desktop/baidu_panorama/` |

## 功能

- 下载最高分辨率全景瓦片（8192×4096）
- 拼接为等距柱状投影全景图
- BD09MC → WGS84 坐标转换
- 注入 EXIF GPS 坐标和拍摄日期
- 注入 Google Photo Sphere XMP 元数据

详细文档见 [SKILL.md](SKILL.md)。
