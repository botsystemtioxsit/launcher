#pragma once
#include <QString>

// Уведомления через Ghost Shell Launcher. Если лаунчер запущен (он работает в трее), Gram не показывает своё всплывающее
// сообщение, а кладёт маленький файл в общую папку уведомлений — лаунчер подберёт его и покажет одним значком.
// Нет лаунчера — вызывающий показывает своё, как раньше.
namespace NotifyHub {
bool launcherRunning();
// true — уведомление передано лаунчеру, своё показывать не нужно
bool send(const QString &app, const QString &title, const QString &text, const QString &launch);
}
