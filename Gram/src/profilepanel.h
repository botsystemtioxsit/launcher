#pragma once
#include <QFrame>
#include <QJsonObject>
#include <QPointer>
#include <QStringList>
#include <functional>

class Session;
class QLabel;
class QVBoxLayout;

// Левая панель профиля (макет владельца): карточка с ником на градиенте, канал, информация, подарки.
// Данные берутся из Telegram (getUser, getUserFullInfo, getChat, getReceivedGifts); пока их нет — карточки пустые.
class QScrollArea;
class QVariantAnimation;

class ProfilePanel : public QFrame {
    Q_OBJECT
public:
    explicit ProfilePanel(Session *s, QWidget *parent = nullptr);
    void reload(bool force = false);                // обновить; без force — не чаще раза в минуту
    void refreshLook();                             // тема или скругление изменились

    // Чистые функции (проверяются в --selftest-logic).
    struct GiftSummary { int total = 0, nft = 0; QStringList names; };
    static GiftSummary giftSummary(const QJsonObject &received);   // receivedGifts / userGifts → сколько всего, сколько NFT, названия
    static QString birthdayLine(const QJsonObject &birthdate);    // «1.01.1990 (36 лет)» или пусто

    std::function<void()> onProfile, onSettings;
    std::function<void(QWidget *)> onMenu;          // «⋯»: общее меню приложения
    std::function<void(qint64)> onOpenChat;
signals:
    void relayout();
private:
    class Card;
    Session *s_;
    qint64 reloaded_ = 0;
    Card *nick_ = nullptr, *channel_ = nullptr, *info_ = nullptr, *gifts_ = nullptr;
    QLabel *nickName_ = nullptr, *nickSub_ = nullptr, *nickAvatar_ = nullptr;
    QLabel *chTitle_ = nullptr, *chSub_ = nullptr, *chAvatar_ = nullptr;
    QVBoxLayout *infoLay_ = nullptr, *giftLay_ = nullptr;
    QLabel *giftHead_ = nullptr;
    QString name_, username_;
    qint64 channelId_ = 0;
    void setInfo(const QList<QPair<QString, QString>> &rows);
    void setGifts(const GiftSummary &g, bool known);
    void paintNickText();
};

// Выезжающая слева панель: ProfilePanel в прокручиваемой плашке поверх чатов; закрывается щелчком мимо, Esc или повторным
// нажатием на аватар. Родитель — страница чатов; размер по родителю задаёт MainWindow (событие Resize).
class ProfileDrawer : public QWidget {
    Q_OBJECT
public:
    ProfileDrawer(Session *s, QWidget *page);
    ProfilePanel *panel() const { return panel_; }
    bool isOpen() const { return open_; }
    void setOpen(bool on, bool animate = true);
    void relayout();                                // после смены размера страницы
signals:
    void closed();
protected:
    void paintEvent(QPaintEvent *) override;
    void mousePressEvent(QMouseEvent *e) override;
    void keyPressEvent(QKeyEvent *e) override;
private:
    ProfilePanel *panel_;
    QScrollArea *scroll_;
    QVariantAnimation *anim_;
    bool open_ = false;
    double t_ = 0;                                  // 0 — спрятана, 1 — выехала
    void apply();
};
