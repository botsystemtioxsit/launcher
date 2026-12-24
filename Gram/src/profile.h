#pragma once
#include <QDialog>
#include <QJsonObject>

class Session;
class QLabel;
class QVBoxLayout;
class QHBoxLayout;
class QListWidget;

// Профиль человека, группы или канала: что видно в обычном Telegram при нажатии на шапку чата.
class ProfileDialog : public QDialog {
    Q_OBJECT
public:
    // chatId — открыть по номеру чата; userId — открыть человека (чат с ним может ещё не существовать).
    ProfileDialog(Session *s, qint64 chatId, qint64 userId, QWidget *parent = nullptr);
signals:
    void writeTo(qint64 userId);            // «Написать»
    void openChat(qint64 chatId);           // открыть чат (из списка участников и т. п.)
    void openSettings();                    // «Настройки» в своём профиле
protected:
    void paintEvent(QPaintEvent *) override;
private:
    Session *s_;
    qint64 chatId_ = 0, userId_ = 0;
    bool self_ = false;
    QLabel *avatar_, *name_, *status_;
    QHBoxLayout *actions_;
    QVBoxLayout *info_;
    QListWidget *members_ = nullptr;
    void resolve();
    void loadUser(qint64 uid);
    void loadSupergroup(qint64 id);
    void loadBasicGroup(qint64 id);
    void loadMedia(qint64 chat);
    void addInfo(const QString &title, const QString &value, bool copyable = true);
    void addAction(const QString &text, std::function<void()> fn);
    void fillMembers(const QJsonArray &members);
};

// Список заблокированных с кнопкой «Разблокировать».
void showBlockedList(Session *s, QWidget *parent);

// Папки с чатами: список, создать, переименовать, удалить.
void showFolders(Session *s, QWidget *parent);
