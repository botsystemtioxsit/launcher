"""Картинка для видеочата: подготовка из файла и превращение в сырое видео (без ffmpeg).

Картинка хранится в скрипте строкой base64 (JPEG ≤ 200 КБ, вписана в 640×360 на чёрном фоне),
поэтому она сама едет в облачный пакет. Программа показывает её как неподвижное видео."""
import base64
import io

W, H = 640, 360
FPS = 1
FRAMES = 120                      # 2 минуты по кадру в секунду; дальше поток запускается заново
MAX_BYTES = 200000


def prepare(path):
    """Файл-картинка → строка base64 с JPEG 640×360. Бросает ValueError с понятным текстом."""
    from PIL import Image
    try:
        img = Image.open(path)
        img.load()
    except Exception:
        raise ValueError('не удалось открыть картинку (нужен .jpg, .png, .gif или .webp)')
    img = img.convert('RGB')
    img.thumbnail((W, H))
    canvas = Image.new('RGB', (W, H), (0, 0, 0))
    canvas.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
    for q in (88, 80, 70, 60, 50):
        buf = io.BytesIO()
        canvas.save(buf, 'JPEG', quality=q)
        if buf.tell() <= MAX_BYTES:
            return base64.b64encode(buf.getvalue()).decode('ascii')
    raise ValueError('картинка слишком тяжёлая')


def frame_i420(b64):
    """base64 с JPEG → один кадр сырого видео I420 (то, что ждёт библиотека звонков)."""
    from PIL import Image
    img = Image.open(io.BytesIO(base64.b64decode(b64))).convert('RGB')
    if img.size != (W, H):
        canvas = Image.new('RGB', (W, H), (0, 0, 0))
        img.thumbnail((W, H))
        canvas.paste(img, ((W - img.width) // 2, (H - img.height) // 2))
        img = canvas
    y, u, v = img.convert('YCbCr').split()
    return y.tobytes() + u.reduce(2).tobytes() + v.reduce(2).tobytes()


def write_video(b64, path):
    """Пишет файл сырого видео: один и тот же кадр FRAMES раз."""
    frame = frame_i420(b64)
    assert len(frame) == W * H * 3 // 2
    with open(path, 'wb') as f:
        for _ in range(FRAMES):
            f.write(frame)
    return path
