"""Bounded recovery for sideways raster pages, without changing the source PDF."""
from PIL import Image


def rotate(image, degrees):
    if degrees == 90:
        return image.transpose(Image.Transpose.ROTATE_270)
    if degrees == 270:
        return image.transpose(Image.Transpose.ROTATE_90)
    return image


def statistics(lines):
    horizontal = vertical = strong = 0
    for line in lines:
        if len(line.get("text", "").strip()) < 3:
            continue
        polygon = line.get("polygon", [])
        if len(polygon) < 4:
            continue
        width = max(p[0] for p in polygon)-min(p[0] for p in polygon)
        height = max(p[1] for p in polygon)-min(p[1] for p in polygon)
        if height > 1.45*width:
            vertical += 1
        elif width > 1.45*height:
            horizontal += 1
            strong += line.get("score", 0) >= .90
    return horizontal, vertical, strong


def recover(image, lines, classify, read):
    """Retry only when most detected multi-character lines are vertical."""
    h, v, strong = statistics(lines)
    role, _ = classify(lines)
    if v < 8 or v < .70*(h+v):
        return image, lines, 0
    choices = []
    for degrees in (90, 270):
        upright = rotate(image, degrees)
        fresh = read(upright, f"orientation {degrees}")
        a, b, c = statistics(fresh)
        detected, _ = classify(fresh)
        if a >= 6 and a >= 3*b and c >= max(4, strong+2):
            rank = (detected != "unknown", c, a)
            choices.append((rank, upright, fresh, degrees))
            if detected != "unknown" and c >= 8 and c >= .45*a:
                break
    if not choices:
        return image, lines, 0
    _, upright, fresh, degrees = max(choices, key=lambda item: item[0])
    return upright, fresh, degrees


def original_coordinates(lines, image, degrees):
    """Map upright OCR polygons into original render coordinates for evidence."""
    if not degrees:
        return lines
    def point(p):
        x, y = p
        if degrees == 90:
            return [y, image.height-x]
        return [image.width-y, x]
    return [{**line, "polygon": [point(p) for p in line.get("polygon", [])]} for line in lines]
