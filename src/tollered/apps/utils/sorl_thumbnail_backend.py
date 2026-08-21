import os
from tempfile import NamedTemporaryFile

from django.conf import settings
from PIL import Image
from sorl.thumbnail import default
from sorl.thumbnail.base import ThumbnailBackend
from sorl.thumbnail.parsers import parse_geometry


class TolleredThumbnailBackend(ThumbnailBackend):
    def _create_thumbnail(self, source_image, geometry_string, options, thumbnail):
        """
        Creates the thumbnail by using default.engine
        """

        img = source_image
        fill_color = "#ffffff"

        if img.mode in ("RGBA", "LA"):
            # Necessary because of "Bad Transparency Mask"
            if img.mode == "LA":
                img = img.convert("RGBA")
            # If we have forced a specific format, then we will also force the
            # background color to be set
            if options.get("format"):
                extension = source_image.format.lower()
                background = Image.new(img.mode[:-1], img.size, fill_color)
                background.paste(img, (0, 0), img)
                storage_prefix = "/".join((settings.MEDIA_ROOT, "cache", "tmp"))
                if not os.path.exists(storage_prefix):
                    os.makedirs(storage_prefix)
                temp_img = NamedTemporaryFile(
                    mode="wb+", suffix="." + extension, dir=storage_prefix
                )
                background.save(temp_img)
                source_image = img
            # If we did not force the format, we will silently convert to PNG
            # output
            else:
                options["format"] = "PNG"

        ratio = default.engine.get_image_ratio(source_image, options)
        geometry = parse_geometry(geometry_string, ratio)
        image = default.engine.create(source_image, geometry, options)
        default.engine.write(image, options, thumbnail)
        # It's much cheaper to set the size here
        size = default.engine.get_image_size(image)
        thumbnail.set_size(size)
