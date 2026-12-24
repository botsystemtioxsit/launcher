"""Ghost Shell Message: режим «Призрак» (владелец: читать и не светиться).

Что делает (только то, что проверено по исходникам Telegram для Android):
 - не отправляет «печатает…» / «записывает голосовое…» (MessagesController.sendTyping);
 - не отправляет собеседнику отметку «прочитано» (MessagesController.completeReadTask) —
   сообщения у вас на экране прочитанными выглядят, у собеседника остаются непрочитанными.
Чего НЕ делает: не скрывает «в сети» (это отдельный запрос из сетевого слоя на C++, трогать его
без проверки на телефоне рискованно) — в README и в интерфейсе об этом сказано честно.
Включатель — настройка `gm_ghost` в общих настройках приложения (по умолчанию выключено).
"""
import pathlib

JAVA = '''package org.telegram.messenger;

/** Режим «Призрак» Ghost Shell Message: не слать «печатает…» и отметку «прочитано». */
public class GhostMode {
    public static final String KEY = "gm_ghost";

    public static boolean enabled() {
        try {
            return MessagesController.getGlobalMainSettings().getBoolean(KEY, false);
        } catch (Throwable e) {
            return false;
        }
    }

    public static void set(boolean on) {
        MessagesController.getGlobalMainSettings().edit().putBoolean(KEY, on).apply();
    }
}
'''


def _rw(path, old, new, log):
    p = pathlib.Path(path)
    s = p.read_text(encoding='utf-8')
    if s.count(old) != 1:
        raise SystemExit(f'ПРАВКА НЕ ПРИМЕНИЛАСЬ ({s.count(old)} совпадений): {p} :: {old[:60]}')
    p.write_text(s.replace(old, new), encoding='utf-8')


def apply(R, log):
    R = pathlib.Path(R)
    base = R / 'TMessagesProj/src/main/java/org/telegram/messenger'
    (base / 'GhostMode.java').write_text(JAVA, encoding='utf-8')
    mc = base / 'MessagesController.java'
    _rw(mc,
        'public boolean sendTyping(long dialogId, long threadMsgId, int action, String emojicon, int classGuid) {\n',
        'public boolean sendTyping(long dialogId, long threadMsgId, int action, String emojicon, int classGuid) {\n'
        '        if (GhostMode.enabled()) {\n            return false;\n        }\n', log)
    _rw(mc,
        'private void completeReadTask(ReadTask task) {\n',
        'private void completeReadTask(ReadTask task) {\n'
        '        if (GhostMode.enabled()) {\n            return;\n        }\n', log)
    log('режим «Призрак»: нет «печатает…» и отметки «прочитано» (включатель gm_ghost)')
