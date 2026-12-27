#pragma once
#include <QAction>
#include <QMenu>
#include <QPixmap>
#include <QString>
#include <QWidget>

// Меню телефона. Всплывающее окно QMenu на Android принимает нажатия «со сдвигом» (нажимаешь «Настройки» — срабатывает соседний пункт).
// Поэтому на телефоне меню показывается ПАНЕЛЬЮ ВНУТРИ окна приложения: снизу (контекстные меню) или выезжает слева, как в Telegram
// (меню аккаунта: шапка с аватаром и пункты со значками). Возвращает выбранный пункт (nullptr — закрыли), пункты с подменю
// открывают вложенную панель.
struct SheetHeader {
    QString name, sub;
    QPixmap avatar;
};
QAction *sheetExec(QMenu *menu, QWidget *anchor, const SheetHeader *header = nullptr);
