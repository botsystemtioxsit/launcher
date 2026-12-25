#pragma once
#include <QScrollArea>
#include <QDialog>
#include <QJsonArray>
#include <QJsonObject>
#include <QHash>
#include <QList>
#include <QPair>
#include <QSet>
#include <functional>

class Session;
class QLabel;
class QVBoxLayout;
class QHBoxLayout;
class QGridLayout;
class QListWidget;
class QTabBar;
class QComboBox;
class QLineEdit;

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
public:
    void setEmbedded() { embedded_ = true; if (area_) area_->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff); }       // лежит в правой колонке: фон рисует колонка
private:
    bool embedded_ = false;
    QScrollArea *area_ = nullptr;
    Session *s_;
    qint64 chatId_ = 0, userId_ = 0;
    bool self_ = false;
    QLabel *avatar_, *name_, *status_;
    QGridLayout *actions_;
    QHBoxLayout *badges_;
    QVBoxLayout *info_, *extras_;
    QListWidget *members_ = nullptr, *mediaList_ = nullptr;
    QWidget *mediaBox_ = nullptr, *membersBox_ = nullptr;
    QTabBar *mediaTabs_ = nullptr;
    QComboBox *memberFilter_ = nullptr;
    QLineEdit *memberSearch_ = nullptr;
    qint64 mediaChat_ = 0, sgId_ = 0;
    QSet<int> mediaLoaded_;
    QString mediaErr_;
    struct Row { QString title, sub, url; qint64 chat = 0; QString icon; };
    QHash<int, QList<Row>> mediaRows_;
    QJsonArray basicMembers_;
    void resolve();
    void loadUser(qint64 uid);
    void loadSupergroup(qint64 id);
    void loadBasicGroup(qint64 id);
    void loadMembers();
    void applyBasicFilter();
    void loadMedia(qint64 chat);
    void loadMediaList(int tab);
    void showMedia(int tab);
    void addInfo(const QString &title, const QString &value, bool copyable = true);
    void addAction(const QString &text, std::function<void()> fn, const QString &icon = QString());
    void addMenu(const QList<QPair<QString, std::function<void()>>> &items);
    void addCard(const QString &title, const QString &text, std::function<void()> fn, const QString &icon = QString());
    void muteAction(qint64 chat, bool muted);
    void fillMembers(const QJsonArray &members);
};

// Список заблокированных с кнопкой «Разблокировать».
void showBlockedList(Session *s, QWidget *parent);

// Папки с чатами: список, создать, переименовать, удалить.
void showFolders(Session *s, QWidget *parent);
