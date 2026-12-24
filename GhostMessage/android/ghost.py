"""Ghost Shell Message: режим «Призрак» (владелец: читать и не светиться).

Что делает (только то, что проверено по исходникам Telegram для Android):
 - не отправляет «печатает…» / «записывает голосовое…» (MessagesController.sendTyping);
 - не отправляет собеседнику отметку «прочитано» (MessagesController.completeReadTask) —
   сообщения у вас на экране прочитанными выглядят, у собеседника остаются непрочитанными.
Чего НЕ делает: не скрывает «в сети» (это отдельный запрос из сетевого слоя на C++, трогать его
без проверки на телефоне рискованно) — в README и в интерфейсе об этом сказано честно.
Включатель — настройка `gm_ghost` (по умолчанию выключено); переключатель «Режим Призрак» стоит в
Настройки → Конфиденциальность (последняя строка, рядом с «Предпросмотр ссылок в секретных чатах»).
"""
import pathlib

JAVA = '''package org.telegram.messenger;

/** Режим «Призрак» Ghost Shell Message: не слать «печатает…» и отметку «прочитано». */
public class GhostMode {
    public static final String KEY = "gm_ghost";
    /** Истина только пока человек сам жмёт «Отметить прочитанным» в списке чатов («Прочитаю сам»). */
    public static boolean manual = false;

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
        '        if (GhostMode.enabled() && !GhostMode.manual) {\n            return;\n        }\n', log)
    dl = R / 'TMessagesProj/src/main/java/org/telegram/ui/DialogsActivity.java'
    _rw(dl, 'package org.telegram.ui;\n', 'package org.telegram.ui;\n\nimport org.telegram.messenger.GhostMode;\n', log)
    _rw(dl, '\n\n        getMessagesController().markMentionsAsRead(did, 0);\n        getMessagesController().markDialogAsRead(did, dialog.top_message, dialog.top_message, dialog.last_message_date, false, 0, 0, true, 0);\n',
        '\n\n        getMessagesController().markMentionsAsRead(did, 0);\n'
        '        GhostMode.manual = true;\n'
        '        try {\n'
        '            getMessagesController().markDialogAsRead(did, dialog.top_message, dialog.top_message, dialog.last_message_date, false, 0, 0, true, 0);\n'
        '        } finally {\n'
        '            GhostMode.manual = false;\n'
        '        }\n', log)
    ui = R / 'TMessagesProj/src/main/java/org/telegram/ui/PrivacySettingsActivity.java'
    _rw(ui, 'package org.telegram.ui;\n', 'package org.telegram.ui;\n\nimport org.telegram.messenger.GhostMode;\n', log)
    _rw(ui, '    private int secretWebpageRow;\n', '    private int secretWebpageRow;\n    private int ghostModeRow;\n', log)
    _rw(ui, '        secretWebpageRow = rowCount++;\n        secretDetailRow = rowCount++;\n',
        '        secretWebpageRow = rowCount++;\n        ghostModeRow = rowCount++;\n        secretDetailRow = rowCount++;\n', log)
    _rw(ui, '            } else if (position == secretWebpageRow) {\n                if (getMessagesController().secretWebpagePreview == 1) {\n',
        '            } else if (position == ghostModeRow) {\n'
        '                GhostMode.set(!GhostMode.enabled());\n'
        '                if (view instanceof TextCheckCell) {\n'
        '                    ((TextCheckCell) view).setChecked(GhostMode.enabled());\n'
        '                }\n'
        '            } else if (position == secretWebpageRow) {\n                if (getMessagesController().secretWebpagePreview == 1) {\n', log)
    _rw(ui, '|| position == secretWebpageRow || position == webSessionsRow',
        '|| position == secretWebpageRow || position == ghostModeRow || position == webSessionsRow', log)
    _rw(ui, '                    if (position == secretWebpageRow) {\n                        textCheckCell.setTextAndCheck(',
        '                    if (position == ghostModeRow) {\n'
        '                        textCheckCell.setTextAndCheck("Режим «Призрак»: без «печатает…» и «прочитано»", GhostMode.enabled(), false);\n'
        '                    } else if (position == secretWebpageRow) {\n                        textCheckCell.setTextAndCheck(', log)
    _rw(ui, '} else if (position == secretWebpageRow || position == contactsSyncRow || position == contactsSuggestRow || position == newChatsRow) {\n                return 3;',
        '} else if (position == secretWebpageRow || position == ghostModeRow || position == contactsSyncRow || position == contactsSuggestRow || position == newChatsRow) {\n                return 3;', log)
    log('режим «Призрак»: нет «печатает…» и отметки «прочитано»; переключатель в Конфиденциальности (gm_ghost)')
