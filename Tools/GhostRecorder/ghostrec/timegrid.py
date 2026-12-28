"""Отрезки по мировому времени: границы — кратные N минутам от начала эпохи (UTC)."""


def next_boundary(ts, minutes):
    step = int(minutes) * 60
    return (int(ts) // step + 1) * step


def segment_end(start, minutes, min_len_min=10):
    """Конец отрезка, начавшегося в `start`: ближайшая граница сетки. Если до неё меньше
    `min_len_min` минут (и отрезок длиннее этого), берём следующую — крошечные файлы не нужны."""
    step = int(minutes) * 60
    end = next_boundary(start, minutes)
    if step > min_len_min * 60 and end - int(start) < min_len_min * 60:
        end += step
    return end
