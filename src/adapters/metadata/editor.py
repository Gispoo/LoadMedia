import piexif
from datetime import datetime
from pathlib import Path


def apply_datetime_to_jpeg(path: Path, dt: datetime):
    exif_dict = piexif.load(str(path))
    dt_str = dt.strftime("%Y:%m:%d %H:%M:%S")
    exif_dict["Exif"][piexif.ExifIFD.DateTimeOriginal] = dt_str
    exif_dict["0th"][piexif.ImageIFD.DateTime] = dt_str
    piexif.insert(piexif.dump(exif_dict), str(path))
