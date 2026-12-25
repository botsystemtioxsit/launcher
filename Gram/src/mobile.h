#pragma once
// Вид для телефона: включён на Android, а на компьютере — только для проверки (переменная GSG_MOBILE=1).
#include <QAbstractScrollArea>
#include <QByteArray>
#include <QtGlobal>

inline bool uiMobile() {
#ifdef Q_OS_ANDROID
    return true;
#else
    static const bool on = qEnvironmentVariableIntValue("GSG_MOBILE") == 1;
    return on;
#endif
}

// Прокрутка пальцем (с инерцией) для списка или прокручиваемой области, и «долгое нажатие» = контекстное меню.
// Обычный Qt на телефоне прокручивает только полосой — поэтому нажатия «не срабатывали».
void touchify(QAbstractScrollArea *area);
// Для всех прокручиваемых областей приложения сразу (на телефоне ставится один раз при запуске).
void installTouchFilter();
