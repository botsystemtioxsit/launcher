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


JAVA_HIDDEN = '''package org.telegram.messenger;

import android.content.SharedPreferences;

import org.telegram.tgnet.TLRPC;

import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashSet;

/** Скрытые чаты Ghost Shell Message: прячутся из основного списка, пока не введён код. Это замок от случайного взгляда, а не защита данных. */
public class GhostHidden {
    public static boolean unlocked = false;

    private static SharedPreferences sp() {
        return MessagesController.getGlobalMainSettings();
    }

    private static String idsKey(int account) {
        return "gm_hidden_" + account;
    }

    private static HashSet<Long> ids(int account) {
        HashSet<Long> out = new HashSet<>();
        try {
            String s = sp().getString(idsKey(account), "");
            if (s != null && s.length() > 0) {
                for (String part : s.split(",")) {
                    try {
                        out.add(Long.parseLong(part.trim()));
                    } catch (Throwable ignore) {
                    }
                }
            }
        } catch (Throwable ignore) {
        }
        return out;
    }

    private static void save(int account, HashSet<Long> set) {
        StringBuilder sb = new StringBuilder();
        for (Long id : set) {
            if (sb.length() > 0) {
                sb.append(',');
            }
            sb.append(id);
        }
        sp().edit().putString(idsKey(account), sb.toString()).apply();
    }

    private static String hash(String code) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] d = md.digest(("ghostshell.hidden.v1:" + code).getBytes("UTF-8"));
            StringBuilder sb = new StringBuilder();
            for (byte b : d) {
                sb.append(String.format("%02x", b));
            }
            return sb.toString();
        } catch (Throwable e) {
            return "";
        }
    }

    public static boolean hasCode() {
        String s = sp().getString("gm_hcode", "");
        return s != null && s.length() > 0;
    }

    public static void setCode(String code) {
        sp().edit().putString("gm_hcode", hash(code)).apply();
    }

    public static boolean check(String code) {
        return hasCode() && hash(code).equals(sp().getString("gm_hcode", ""));
    }

    public static boolean isHidden(int account, long dialogId) {
        return ids(account).contains(dialogId);
    }

    /** Если хоть один из выбранных не скрыт — скрывает всех, иначе показывает всех. Возвращает true, если скрыли. */
    public static boolean toggle(int account, ArrayList<Long> dialogs) {
        HashSet<Long> set = ids(account);
        boolean anyVisible = false;
        for (Long id : dialogs) {
            if (!set.contains(id)) {
                anyVisible = true;
            }
        }
        for (Long id : dialogs) {
            if (anyVisible) {
                set.add(id);
            } else {
                set.remove(id);
            }
        }
        save(account, set);
        return anyVisible;
    }

    public static ArrayList<TLRPC.Dialog> filter(int account, ArrayList<TLRPC.Dialog> list) {
        if (unlocked || list == null) {
            return list;
        }
        HashSet<Long> set = ids(account);
        if (set.isEmpty()) {
            return list;
        }
        ArrayList<TLRPC.Dialog> out = new ArrayList<>(list.size());
        for (TLRPC.Dialog d : list) {
            if (d == null || !set.contains(d.id)) {
                out.add(d);
            }
        }
        return out;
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
    (base / 'GhostHidden.java').write_text(JAVA_HIDDEN, encoding='utf-8')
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
    _rw(dl, 'package org.telegram.ui;\n', 'package org.telegram.ui;\n\nimport org.telegram.messenger.GhostMode;\nimport org.telegram.messenger.GhostHidden;\n', log)
    _rw(dl, '\n\n        getMessagesController().markMentionsAsRead(did, 0);\n        getMessagesController().markDialogAsRead(did, dialog.top_message, dialog.top_message, dialog.last_message_date, false, 0, 0, true, 0);\n',
        '\n\n        getMessagesController().markMentionsAsRead(did, 0);\n'
        '        GhostMode.manual = true;\n'
        '        try {\n'
        '            getMessagesController().markDialogAsRead(did, dialog.top_message, dialog.top_message, dialog.last_message_date, false, 0, 0, true, 0);\n'
        '        } finally {\n'
        '            GhostMode.manual = false;\n'
        '        }\n', log)
    _rw(dl, '                return messagesController.dialogsUnreadOnly;\n            }\n            return messagesController.getDialogs(folderId);\n',
        '                return GhostHidden.filter(currentAccount, messagesController.dialogsUnreadOnly);\n            }\n            return GhostHidden.filter(currentAccount, messagesController.getDialogs(folderId));\n', log)
    _rw(dl, '        blockItem = otherItem.addSubItem(block, R.drawable.msg_block, LocaleController.getString(R.string.BlockUser));\n',
        '        blockItem = otherItem.addSubItem(block, R.drawable.msg_block, LocaleController.getString(R.string.BlockUser));\n'
        '        otherItem.addSubItem(9101, R.drawable.msg_archive, "Скрыть или показать (Призрак)");\n', log)
    _rw(dl, '                } else if (id == pin || id == read || id == delete || id == clear || id == mute || id == archive || id == block || id == archive2 || id == pin2) {\n',
        '                } else if (id == 9101) {\n'
        '                    GhostHidden.toggle(currentAccount, new ArrayList<>(selectedDialogs));\n'
        '                    hideActionMode(false);\n'
        '                    getNotificationCenter().postNotificationName(NotificationCenter.dialogsNeedReload);\n'
        '                } else if (id == pin || id == read || id == delete || id == clear || id == mute || id == archive || id == block || id == archive2 || id == pin2) {\n', log)
    ui = R / 'TMessagesProj/src/main/java/org/telegram/ui/PrivacySettingsActivity.java'
    _rw(ui, 'package org.telegram.ui;\n', 'package org.telegram.ui;\n\nimport org.telegram.messenger.GhostMode;\nimport org.telegram.messenger.GhostHidden;\n', log)
    _rw(ui, '    private int secretWebpageRow;\n', '    private int secretWebpageRow;\n    private int ghostModeRow;\n    private int ghostHiddenRow;\n', log)
    _rw(ui, '        secretWebpageRow = rowCount++;\n        secretDetailRow = rowCount++;\n',
        '        secretWebpageRow = rowCount++;\n        ghostModeRow = rowCount++;\n        ghostHiddenRow = rowCount++;\n        secretDetailRow = rowCount++;\n', log)
    _rw(ui, '            } else if (position == secretWebpageRow) {\n                if (getMessagesController().secretWebpagePreview == 1) {\n',
        '            } else if (position == ghostHiddenRow) {\n'
        '                if (GhostHidden.unlocked) {\n'
        '                    GhostHidden.unlocked = false;\n'
        '                    if (view instanceof TextCheckCell) {\n'
        '                        ((TextCheckCell) view).setChecked(false);\n'
        '                    }\n'
        '                    getNotificationCenter().postNotificationName(NotificationCenter.dialogsNeedReload);\n'
        '                } else {\n'
        '                    final boolean firstCode = !GhostHidden.hasCode();\n'
        '                    final android.widget.EditText codeEdit = new android.widget.EditText(getParentActivity());\n'
        '                    codeEdit.setInputType(android.text.InputType.TYPE_CLASS_NUMBER | android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD);\n'
        '                    AlertDialog.Builder codeBuilder = new AlertDialog.Builder(getParentActivity());\n'
        '                    codeBuilder.setTitle(firstCode ? "Придумайте код (4+ цифр) для скрытых чатов" : "Код для скрытых чатов");\n'
        '                    codeBuilder.setView(codeEdit);\n'
        '                    codeBuilder.setPositiveButton("OK", (dlg, which) -> {\n'
        '                        String code = codeEdit.getText().toString().trim();\n'
        '                        if (code.length() >= 4) {\n'
        '                            if (firstCode) {\n'
        '                                GhostHidden.setCode(code);\n'
        '                                GhostHidden.unlocked = true;\n'
        '                            } else if (GhostHidden.check(code)) {\n'
        '                                GhostHidden.unlocked = true;\n'
        '                            }\n'
        '                        }\n'
        '                        if (view instanceof TextCheckCell) {\n'
        '                            ((TextCheckCell) view).setChecked(GhostHidden.unlocked);\n'
        '                        }\n'
        '                        getNotificationCenter().postNotificationName(NotificationCenter.dialogsNeedReload);\n'
        '                    });\n'
        '                    codeBuilder.setNegativeButton("Отмена", null);\n'
        '                    showDialog(codeBuilder.create());\n'
        '                }\n'
        '            } else if (position == ghostModeRow) {\n'
        '                GhostMode.set(!GhostMode.enabled());\n'
        '                if (view instanceof TextCheckCell) {\n'
        '                    ((TextCheckCell) view).setChecked(GhostMode.enabled());\n'
        '                }\n'
        '            } else if (position == secretWebpageRow) {\n                if (getMessagesController().secretWebpagePreview == 1) {\n', log)
    _rw(ui, '|| position == secretWebpageRow || position == webSessionsRow',
        '|| position == secretWebpageRow || position == ghostModeRow || position == ghostHiddenRow || position == webSessionsRow', log)
    _rw(ui, '                    if (position == secretWebpageRow) {\n                        textCheckCell.setTextAndCheck(',
        '                    if (position == ghostHiddenRow) {\n'
        '                        textCheckCell.setTextAndCheck("Скрытые чаты: показаны (нужен код)", GhostHidden.unlocked, false);\n'
        '                    } else if (position == ghostModeRow) {\n'
        '                        textCheckCell.setTextAndCheck("Режим «Призрак»: без «печатает…» и «прочитано»", GhostMode.enabled(), false);\n'
        '                    } else if (position == secretWebpageRow) {\n                        textCheckCell.setTextAndCheck(', log)
    _rw(ui, '} else if (position == secretWebpageRow || position == contactsSyncRow || position == contactsSuggestRow || position == newChatsRow) {\n                return 3;',
        '} else if (position == secretWebpageRow || position == ghostModeRow || position == ghostHiddenRow || position == contactsSyncRow || position == contactsSuggestRow || position == newChatsRow) {\n                return 3;', log)
    log('режим «Призрак»: нет «печатает…» и отметки «прочитано»; переключатель в Конфиденциальности (gm_ghost)')
