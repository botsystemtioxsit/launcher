"""Оформление Ghost Shell Message. Каждая правка — точная замена строки в исходниках Telegram;
если Telegram изменит эту строку, сборка остановится с понятным сообщением, а не соберёт молча чужой вид."""
import pathlib

ACCENT_OLD = '0xFF5890C5,'
ACCENT_NEW = '0xFF8B5CF6,'   # фирменный фиолетовый вместо стандартного синего (читается и на светлом, и на тёмном)


def apply(root, log):
    p = pathlib.Path(root) / 'TMessagesProj/src/main/java/org/telegram/ui/ActionBar/Theme.java'
    s = p.read_text(encoding='utf-8')
    if s.count(ACCENT_OLD) < 1:
        raise SystemExit('theme: не найден стандартный акцент Telegram — нужно обновить GhostMessage/android/theme.py')
    # только первое вхождение: первый цвет в списке акцентов темы Blue (он же цвет по умолчанию)
    s = s.replace(ACCENT_OLD, ACCENT_NEW, 1)
    p.write_text(s, encoding='utf-8')
    log('оформление: акцент по умолчанию — фиолетовый (#8B5CF6)')
