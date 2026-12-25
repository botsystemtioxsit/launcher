#pragma once
#include "models.h"
#include <QDateTime>
#include <QDialog>
#include <functional>
#include <QListWidget>

class QLineEdit;
class QKeyEvent;
class QStackedWidget;
class QPlainTextEdit;
class QDateTimeEdit;

// «Настройки»: приватность, лёгкий режим, оформление, скрытые чаты.
class SettingsDialog : public QDialog {
    Q_OBJECT
public:
    SettingsDialog(class Session *session, QWidget *parent = nullptr);
    int pages() const;                          // для проверки вида: сколько разделов
    void openPage(int i);
protected:
    void paintEvent(QPaintEvent *) override;
    void keyPressEvent(QKeyEvent *e) override;
private:
    QListWidget *nav_ = nullptr;
    QStackedWidget *mobile_ = nullptr;      // телефон: список разделов ↔ раздел
};

// Ctrl+K: быстрый переход по чатам.
class QuickSwitcher : public QDialog {
    Q_OBJECT
public:
    QuickSwitcher(const QVector<ChatInfo> &chats, QWidget *parent = nullptr);
    qint64 chosen() const { return chosen_; }
protected:
    bool eventFilter(QObject *o, QEvent *e) override;
private:
    QLineEdit *edit_;
    QListWidget *list_;
    QVector<ChatInfo> all_;
    qint64 chosen_ = 0;
    void refill();
    void accept_();
};

// «Отправить позже»: выбрать дату и время.
class ScheduleDialog : public QDialog {
    Q_OBJECT
public:
    explicit ScheduleDialog(QWidget *parent = nullptr);
    qint64 when() const;
private:
    QDateTimeEdit *dt_;
};

// Личная заметка к чату (видна только вам, на этом компьютере).
class NoteDialog : public QDialog {
    Q_OBJECT
public:
    NoteDialog(const QString &title, const QString &text, QWidget *parent = nullptr);
    QString text() const;
private:
    QPlainTextEdit *edit_;
};

// Закреплённые сообщения чата.
class PinnedDialog : public QDialog {
    Q_OBJECT
public:
    PinnedDialog(const QVector<MsgInfo> &list, std::function<QString(qint64)> nameOf, QWidget *parent = nullptr);
};
