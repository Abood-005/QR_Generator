"""
QR Code Generator with Smart Logo Placement

Usage:
  python qr_generator.py --url <URL> --logo <image_path> [options]
"""

import argparse
import sys
from pathlib import Path

import qrcode
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat


def parse_args():
    parser = argparse.ArgumentParser(
        description="Generate a premium QR code with smart logo placement.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python qr_generator.py --url https://example.com --logo logo.png
  python qr_generator.py --url https://example.com --logo logo.png --output my_qr.png --padding 0 --quiet-zone 2
  python qr_generator.py --url https://example.com --logo logo.png --logo-shape circle --badge-shape circle
  python qr_generator.py --url https://example.com --logo logo.png --no-logo-badge --glow
        """,
    )

    parser.add_argument("--url", required=True, help="URL to encode in the QR code")
    parser.add_argument("--logo", required=True, help="Path to the image/logo to center in the QR code")
    parser.add_argument("--output", default="qr_code.png", help="Output file path (default: qr_code.png)")
    parser.add_argument("--color", default="#000000", help="QR code foreground color (default: #000000)")
    parser.add_argument("--bg", default="#ffffff", help="QR code background color (default: #ffffff)")

    parser.add_argument(
        "--logo-size",
        type=int,
        default=18,
        metavar="PERCENT",
        help="Logo size as %% of scannable QR area, 1-35 (default: 18)",
    )
    parser.add_argument(
        "--logo-shape",
        choices=["auto", "square", "circle"],
        default="auto",
        help="Logo crop shape (default: auto)",
    )
    parser.add_argument(
        "--rounded",
        action="store_true",
        help="Apply rounded corners to square logos (legacy option)",
    )
    parser.add_argument(
        "--no-trim-logo",
        action="store_true",
        help="Keep logo canvas unchanged (disable auto-trimming blank borders)",
    )

    parser.add_argument(
        "--no-logo-badge",
        action="store_true",
        help="Place logo directly on QR (disable badge behind logo)",
    )
    parser.add_argument(
        "--badge-shape",
        choices=["auto", "rounded", "circle"],
        default="auto",
        help="Badge shape behind logo (default: auto)",
    )
    parser.add_argument(
        "--logo-padding",
        type=int,
        default=8,
        help="Badge padding around logo in pixels (default: 8)",
    )

    parser.add_argument(
        "--quiet-zone",
        type=int,
        default=2,
        metavar="MODULES",
        help="Quiet zone in QR modules (default: 2)",
    )
    parser.add_argument(
        "--padding",
        type=int,
        default=0,
        help="Extra outer padding around QR in pixels (default: 0)",
    )
    parser.add_argument(
        "--size",
        type=int,
        default=1000,
        help="Target QR image size in pixels before outer padding (default: 1000)",
    )

    parser.add_argument(
        "--glow",
        action="store_true",
        help="Add a soft glow behind the logo (off by default)",
    )
    parser.add_argument(
        "--no-glow",
        action="store_false",
        dest="glow",
        help=argparse.SUPPRESS,
    )
    parser.set_defaults(glow=False)

    return parser.parse_args()


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    hex_color = hex_color.strip().lstrip("#")
    if len(hex_color) != 6:
        raise ValueError(f"Invalid color '{hex_color}'. Use 6-digit hex like #1a1a2e.")
    try:
        return tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError as exc:
        raise ValueError(f"Invalid color '{hex_color}'. Use 6-digit hex like #1a1a2e.") from exc


def make_rounded(image: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, image.width, image.height], radius=radius, fill=255)
    output = Image.new("RGBA", image.size, (0, 0, 0, 0))
    output.paste(image.convert("RGBA"), mask=mask)
    return output


def trim_logo_canvas(image: Image.Image, tolerance: int = 8) -> Image.Image:
    """
    Trim empty border around logos.
    Handles transparent images and solid-color backgrounds.
    """
    image = image.convert("RGBA")

    alpha = image.split()[3]
    alpha_mask = alpha.point(lambda a: 255 if a > 8 else 0)

    corners = [
        image.getpixel((0, 0)),
        image.getpixel((image.width - 1, 0)),
        image.getpixel((0, image.height - 1)),
        image.getpixel((image.width - 1, image.height - 1)),
    ]
    bg_rgb = (
        sum(px[0] for px in corners) // 4,
        sum(px[1] for px in corners) // 4,
        sum(px[2] for px in corners) // 4,
    )

    flat_rgb = image.convert("RGB")
    bg = Image.new("RGB", image.size, bg_rgb)
    diff = ImageChops.difference(flat_rgb, bg).convert("L")
    color_mask = diff.point(lambda p: 255 if p > tolerance else 0)

    content_mask = ImageChops.lighter(alpha_mask, color_mask)
    bbox = content_mask.getbbox()
    if not bbox:
        return image

    left = max(0, bbox[0] - 2)
    top = max(0, bbox[1] - 2)
    right = min(image.width, bbox[2] + 2)
    bottom = min(image.height, bbox[3] + 2)
    return image.crop((left, top, right, bottom))


def center_crop_square(image: Image.Image) -> Image.Image:
    w, h = image.size
    if w == h:
        return image
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return image.crop((left, top, left + side, top + side))


def average_luma(image: Image.Image) -> float:
    return ImageStat.Stat(image.convert("L")).mean[0]


def should_circle_crop(image: Image.Image) -> bool:
    """
    Heuristic: if image is near-square and corners are bright/consistent while
    center is darker/content-rich, it's probably a circular logo on white bg.
    """
    w, h = image.size
    if abs(w - h) / max(w, h) > 0.12:
        return False

    patch = max(4, min(w, h) // 9)
    corners = [
        image.crop((0, 0, patch, patch)),
        image.crop((w - patch, 0, w, patch)),
        image.crop((0, h - patch, patch, h)),
        image.crop((w - patch, h - patch, w, h)),
    ]
    corner_lumas = [average_luma(c) for c in corners]
    center = image.crop((w // 2 - patch // 2, h // 2 - patch // 2, w // 2 + patch // 2, h // 2 + patch // 2))
    center_luma = average_luma(center)

    corners_similar = (max(corner_lumas) - min(corner_lumas)) < 14
    corners_bright = (sum(corner_lumas) / len(corner_lumas)) > 220
    center_has_content = center_luma < 230

    return corners_similar and corners_bright and center_has_content


def circle_crop(image: Image.Image) -> Image.Image:
    img = center_crop_square(image.convert("RGBA"))
    side = img.width
    mask = Image.new("L", (side, side), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((0, 0, side - 1, side - 1), fill=255)
    out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask=mask)
    return out


def infer_badge_shape(logo: Image.Image, requested_shape: str) -> str:
    if requested_shape != "auto":
        return requested_shape

    w, h = logo.size
    if abs(w - h) / max(w, h) > 0.12:
        return "rounded"

    alpha = logo.split()[3]
    samples = [
        alpha.getpixel((0, 0)),
        alpha.getpixel((w - 1, 0)),
        alpha.getpixel((0, h - 1)),
        alpha.getpixel((w - 1, h - 1)),
    ]
    if sum(1 for s in samples if s < 20) >= 3:
        return "circle"
    return "rounded"


def draw_badge_layer(
    canvas_size: tuple[int, int],
    badge_box: tuple[int, int, int, int],
    shape: str,
    fill: tuple[int, int, int, int],
    outline: tuple[int, int, int, int],
    outline_width: int,
) -> Image.Image:
    layer = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    left, top, right, bottom = badge_box
    width = max(1, right - left)
    height = max(1, bottom - top)

    if shape == "circle":
        draw.ellipse([left, top, right, bottom], fill=fill, outline=outline, width=outline_width)
        return layer

    radius = max(8, min(width, height) // 6)
    draw.rounded_rectangle([left, top, right, bottom], radius=radius, fill=fill, outline=outline, width=outline_width)
    return layer


def add_badge_shadow(
    qr_img: Image.Image,
    badge_box: tuple[int, int, int, int],
    shape: str,
    blur: int = 12,
    offset: int = 5,
    opacity: int = 60,
) -> Image.Image:
    """
    Soft drop shadow under the badge so the logo looks like it floats on the
    QR instead of being pasted on with a hard outline. This is the 'blend'.
    """
    layer = Image.new("RGBA", qr_img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    left, top, right, bottom = badge_box
    box = [left, top + offset, right, bottom + offset]

    if shape == "circle":
        draw.ellipse(box, fill=(0, 0, 0, opacity))
    else:
        radius = max(8, min(right - left, bottom - top) // 6)
        draw.rounded_rectangle(box, radius=radius, fill=(0, 0, 0, opacity))

    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    return Image.alpha_composite(qr_img.convert("RGBA"), layer)


def clear_center_area(
    qr_img: Image.Image,
    badge_box: tuple[int, int, int, int],
    badge_shape: str,
    bg_rgb: tuple[int, int, int],
) -> Image.Image:
    layer = draw_badge_layer(
        canvas_size=qr_img.size,
        badge_box=badge_box,
        shape=badge_shape,
        fill=(*bg_rgb, 255),
        outline=(*bg_rgb, 255),
        outline_width=1,
    )
    return Image.alpha_composite(qr_img.convert("RGBA"), layer)


def clear_under_logo(
    qr_img: Image.Image,
    logo: Image.Image,
    position: tuple[int, int],
    bg_rgb: tuple[int, int, int],
    margin: int = 2,
) -> Image.Image:
    """
    Clear modules only under/around the logo shape for cleaner no-badge output.
    """
    x, y = position
    margin = max(0, margin)
    alpha = logo.split()[3]

    if margin > 0:
        k = margin * 2 + 1
        if k % 2 == 0:
            k += 1
        alpha = alpha.filter(ImageFilter.MaxFilter(size=k))

    layer = Image.new("RGBA", qr_img.size, (0, 0, 0, 0))
    patch = Image.new("RGBA", logo.size, (*bg_rgb, 255))
    layer.paste(patch, (x, y), mask=alpha)
    return Image.alpha_composite(qr_img.convert("RGBA"), layer)


def add_logo_shadow(qr_img: Image.Image, logo: Image.Image, position: tuple[int, int]) -> Image.Image:
    shadow_size = (logo.width + 24, logo.height + 24)
    shadow_pos = (position[0] - 12, position[1] - 12)

    shadow = Image.new("RGBA", qr_img.size, (0, 0, 0, 0))
    ellipse_layer = Image.new("RGBA", shadow_size, (255, 255, 255, 220))
    shadow.paste(ellipse_layer, shadow_pos)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=8))

    return Image.alpha_composite(qr_img.convert("RGBA"), shadow)


def render_qr_base(
    url: str,
    fg_rgb: tuple[int, int, int],
    bg_rgb: tuple[int, int, int],
    size: int,
    quiet_zone: int,
) -> tuple[Image.Image, int, int]:
    quiet_zone = max(0, quiet_zone)
    size = max(200, size)

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=1,
        border=quiet_zone,
    )
    qr.add_data(url)
    qr.make(fit=True)

    base = qr.make_image(fill_color=fg_rgb, back_color=bg_rgb).convert("RGBA")
    matrix_px = base.width
    modules_count = qr.modules_count

    module_px = max(1, size // matrix_px)
    render_px = matrix_px * module_px
    qr_img = base.resize((render_px, render_px), Image.NEAREST)

    return qr_img, modules_count, module_px


def generate_qr(
    url: str,
    logo_path: str,
    output: str,
    color: str,
    bg: str,
    logo_size_pct: int,
    logo_shape: str,
    rounded: bool,
    padding: int,
    quiet_zone: int,
    size: int,
    trim_logo: bool,
    logo_badge: bool,
    badge_shape: str,
    logo_padding: int,
    glow: bool,
    badge_shadow: bool = True,
):
    logo_size_pct = max(1, min(35, logo_size_pct))
    logo_padding = max(0, logo_padding)
    padding = max(0, padding)

    fg_rgb = hex_to_rgb(color)
    bg_rgb = hex_to_rgb(bg)

    qr_img, modules_count, module_px = render_qr_base(
        url=url,
        fg_rgb=fg_rgb,
        bg_rgb=bg_rgb,
        size=size,
        quiet_zone=quiet_zone,
    )

    if padding > 0:
        padded_w = qr_img.width + padding * 2
        padded_h = qr_img.height + padding * 2
        canvas = Image.new("RGBA", (padded_w, padded_h), (*bg_rgb, 255))
        canvas.paste(qr_img, (padding, padding))
        qr_img = canvas

    logo = Image.open(logo_path).convert("RGBA")
    if trim_logo:
        logo = trim_logo_canvas(logo)

    if logo_shape == "circle" or (logo_shape == "auto" and should_circle_crop(logo)):
        logo = circle_crop(logo)
    elif rounded:
        radius = max(6, min(logo.width, logo.height) // 9)
        logo = make_rounded(logo, radius)

    data_area_px = modules_count * module_px
    max_logo_px = int(data_area_px * logo_size_pct / 100)
    logo_w, logo_h = logo.size
    scale = min(max_logo_px / logo_w, max_logo_px / logo_h)
    new_w = max(1, int(logo_w * scale))
    new_h = max(1, int(logo_h * scale))
    logo = logo.resize((new_w, new_h), Image.LANCZOS)

    pos_x = (qr_img.width - new_w) // 2
    pos_y = (qr_img.height - new_h) // 2
    position = (pos_x, pos_y)

    badge_box = (
        max(0, pos_x - logo_padding),
        max(0, pos_y - logo_padding),
        min(qr_img.width - 1, pos_x + new_w + logo_padding),
        min(qr_img.height - 1, pos_y + new_h + logo_padding),
    )

    active_badge_shape = infer_badge_shape(logo, badge_shape)

    if logo_badge:
        qr_img = clear_center_area(qr_img, badge_box, active_badge_shape, bg_rgb)
        if badge_shadow:
            qr_img = add_badge_shadow(qr_img, badge_box, active_badge_shape)
        badge_layer = draw_badge_layer(
            canvas_size=qr_img.size,
            badge_box=badge_box,
            shape=active_badge_shape,
            fill=(255, 255, 255, 255),
            # very light outline; the soft shadow does the heavy lifting for blend
            outline=(238, 238, 238, 255),
            outline_width=1,
        )
        qr_img = Image.alpha_composite(qr_img.convert("RGBA"), badge_layer)
    else:
        qr_img = clear_under_logo(qr_img, logo, position, bg_rgb, margin=max(1, logo_padding // 3))

    if glow:
        qr_img = add_logo_shadow(qr_img, logo, position)

    qr_img.paste(logo, position, mask=logo.split()[3])

    final_img = qr_img.convert("RGB")

    output_path = Path(output)
    if output:
        final_img.save(output_path, format="PNG", dpi=(300, 300), optimize=True)
    return output_path, final_img


def main():
    args = parse_args()

    logo_path = Path(args.logo)
    if not logo_path.exists():
        print(f"[ERROR] Logo file not found: {logo_path}")
        sys.exit(1)

    print()
    print("  QR Code Generator")
    print("  " + "-" * 36)
    print(f"  URL        : {args.url}")
    print(f"  Logo       : {args.logo}")
    print(f"  Output     : {args.output}")
    print(f"  Color/BG   : {args.color} / {args.bg}")
    print(f"  Size       : {args.size}px  |  Quiet zone: {args.quiet_zone} modules  |  Outer pad: {args.padding}px")
    print(f"  Logo size  : {args.logo_size}%  |  Logo shape: {args.logo_shape}  |  Rounded: {args.rounded}")
    print(f"  Trim logo  : {not args.no_trim_logo}  |  Badge: {not args.no_logo_badge} ({args.badge_shape})")
    print(f"  Badge pad  : {args.logo_padding}px  |  Glow: {args.glow}")
    print()

    try:
        out, _ = generate_qr(
            url=args.url,
            logo_path=str(logo_path),
            output=args.output,
            color=args.color,
            bg=args.bg,
            logo_size_pct=args.logo_size,
            logo_shape=args.logo_shape,
            rounded=args.rounded,
            padding=args.padding,
            quiet_zone=args.quiet_zone,
            size=args.size,
            trim_logo=not args.no_trim_logo,
            logo_badge=not args.no_logo_badge,
            badge_shape=args.badge_shape,
            logo_padding=args.logo_padding,
            glow=args.glow,
        )
        print(f"  [OK] QR code saved to: {out.resolve()}")
        print()
    except Exception as exc:
        print(f"  [ERROR] {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
