from io import BytesIO
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import APIError

PURPOSES = ('restaurant_cover','dish_image','note_image')
FORMATS = {'JPEG':('jpg','image/jpeg'), 'PNG':('png','image/png'), 'WEBP':('webp','image/webp')}


def upload_error(status):
    codes = {400:('VALIDATION_ERROR','请求参数不合法'),403:('FORBIDDEN','无权执行此操作'),
             413:('FILE_TOO_LARGE','图片超过配置上限'),415:('UNSUPPORTED_MEDIA_TYPE','图片格式不支持或无法解码')}
    code, message = codes[status]
    return APIError(status_code=status,code=code,message=message)


def process_image(stream, settings):
    chunks, size = [], 0
    while chunk := stream.read(min(65536, settings.upload_max_bytes-size+1)):
        size += len(chunk)
        if size > settings.upload_max_bytes:
            raise upload_error(413)
        chunks.append(chunk)
    data = b''.join(chunks)
    signature = ('JPEG' if data.startswith(b'\xff\xd8\xff') else 'PNG' if data.startswith(b'\x89PNG\r\n\x1a\n')
                 else 'WEBP' if data[:4] == b'RIFF' and data[8:12] == b'WEBP' else None)
    if signature is None:
        raise upload_error(415)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                fmt = image.format
                if fmt != signature or fmt not in FORMATS:
                    raise upload_error(415)
                if image.width*image.height > settings.upload_max_pixels or max(image.size) > settings.upload_max_edge:
                    raise upload_error(413)
                image.verify()
            with Image.open(BytesIO(data)) as image:
                # Bound total decoded work for animated PNG/WebP as well as stills.
                if image.width*image.height*getattr(image,'n_frames',1) > settings.upload_max_pixels:
                    raise upload_error(413)
                orientation = image.getexif().get(274,1)
                reasons = []
                if size >= settings.upload_compress_threshold:
                    reasons.append('compression_threshold')
                if orientation != 1:
                    reasons.append('exif_orientation')
                frames, durations = [], []
                for index in range(getattr(image,'n_frames',1)):
                    image.seek(index)
                    image.load()  # Validate every frame, including files kept byte-for-byte.
                    if reasons:
                        corrected = ImageOps.exif_transpose(image)
                        mode = 'RGB' if fmt == 'JPEG' else 'RGBA' if 'A' in corrected.getbands() or 'transparency' in corrected.info else 'RGB'
                        # A pixel-only image carries no EXIF/GPS/ICC/source text.
                        frames.append(Image.frombytes(mode,corrected.size,corrected.convert(mode).tobytes()))
                        durations.append(image.info.get('duration',0))
                if reasons:
                    output = BytesIO()
                    options = {'quality':settings.upload_quality} if fmt in ('JPEG','WEBP') else {'optimize':True}
                    if len(frames) > 1:
                        options.update(save_all=True,append_images=frames[1:],duration=durations,loop=image.info.get('loop',0))
                        if fmt == 'PNG':
                            options['default_image'] = image.info.get('default_image',False)
                    frames[0].save(output,format=fmt,**options)
                    data = output.getvalue()
                if len(data) > settings.upload_max_bytes:
                    raise upload_error(413)
                return data, *FORMATS[fmt], reasons
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise upload_error(413) from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, TypeError):
        raise upload_error(415) from None
