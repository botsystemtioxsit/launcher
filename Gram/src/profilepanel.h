#pragma once
#include <QColor>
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
class QPushButton;
class QVariantAnimation;

class ProfilePanel : public QFrame {
    Q_OBJECT
public:
    explicit ProfilePanel(Session *s, QWidget *parent = nullptr);
    void reload(bool force = false);                // обновить; без force — не чаще раза в минуту
    void refreshLook();                             // тема или скругление изменились

    // Чистые функции (проверяются в --selftest-logic).
    struct GiftSummary { int total = 0, nft = 0; QStringList names; };
    // Плитка подарка: NFT-подарок рисуется на своём цветном фоне (backdrop), обычный — на тёмном; картинка — стикер подарка.
    struct Tile { QString title, receivedId; int number = 0, fileId = 0; bool nft = false, saved = true; QColor center, edge; QString path; QJsonObject raw; };   // raw — полный receivedGift (окно подарка)
    static QList<Tile> giftTiles(const QJsonObject &received, int limit = 60);
    static QColor rgbOf(const QJsonValue &v);                     // число 0xRRGGBB из Telegram → цвет (неверное → невалидный)
    static GiftSummary giftSummary(const QJsonObject &received);   // receivedGifts / userGifts → сколько всего, сколько NFT, названия
    static QString birthdayLine(const QJsonObject &birthdate);    // «1.01.1990 (36 лет)» или пусто

    std::function<void()> onProfile, onSettings, onClose;   // onClose: «✕» — убрать панель
    std::function<void(QWidget *)> onMenu;          // «⋯»: общее меню приложения
    std::function<void(qint64)> onOpenChat;
signals:
    void relayout();
private:
    class Card;
    Session *s_;
    qint64 reloaded_ = 0;
    Card *nick_ = nullptr, *channel_ = nullptr, *info_ = nullptr, *gifts_ = nullptr;
    QLabel *nickName_ = nullptr, *nickSub_ = nullptr, *nickAvatar_ = nullptr, *nickEmoji_ = nullptr;
    qint64 statusEmoji_ = 0;                         // кастомный эмодзи-статус (Premium) — показывается рядом с именем
    int profileColorId_ = -1;                        // номер цвета профиля; цвет подберётся, когда придёт updateProfileAccentColors
    QLabel *chTitle_ = nullptr, *chSub_ = nullptr, *chAvatar_ = nullptr;
    QVBoxLayout *infoLay_ = nullptr, *giftLay_ = nullptr;
    QLabel *giftHead_ = nullptr;
    QString name_, username_;
    qint64 channelId_ = 0;
    QColor headA_, headB_;                           // цвета шапки профиля: Premium-цвет, NFT-статус или фон NFT-подарка
    QList<Tile> tiles_;
    QWidget *tileHost_ = nullptr;
    QPushButton *chPen_ = nullptr;
    QString bio_, address_;
    QJsonObject birthdate_;
    void setHeadColors(const QColor &a, const QColor &b);
    void applyUserColors(const QJsonObject &user);       // цвет шапки: статус-NFT, Premium-цвет профиля
    void gotGiftColors();                                // запасной цвет шапки — фон первого NFT-подарка
    bool headFromUser_ = false, premium_ = false;
    void applyTiles();
    void editInfo();
    void editChannel();
    void editGifts();
    void showAllGifts();                                 // окно «все подарки» (подгружает по 50)
    void applyProfileColor();
    void setInfo(const QList<QPair<QString, QString>> &rows);
    void setGifts(const GiftSummary &g, bool known);
    QPushButton *pencil(const QString &tip);
    void paintNickText();
};

// Выезжающая слева панель: колонка в самом экране (слева от аватара и ленты чатов). Нажатие на аватар выдвигает её с левого края,
// остальные части экрана сдвигаются вправо; затемнения нет, и с панелью, и с чатами можно работать одновременно.
class ProfileDrawer : public QWidget {
    Q_OBJECT
public:
    explicit ProfileDrawer(Session *s, QWidget *parent = nullptr);
    ProfilePanel *panel() const { return panel_; }
    bool isOpen() const { return open_; }
    void setOpen(bool on, bool animate = true);
signals:
    void closed();
protected:
    void paintEvent(QPaintEvent *) override;
    void resizeEvent(QResizeEvent *) override;
private:
    ProfilePanel *panel_;
    QScrollArea *scroll_;
    QVariantAnimation *anim_;
    bool open_ = false;
    double t_ = 0;                                  // 0 — спрятана, 1 — выдвинута
    void apply();
};

// Выдвижная колонка справа: профиль чата, канала, бота или другого человека. Растёт от нуля у правого края, остальной экран
// сдвигается влево, затемнения нет — с профилем и с чатами можно работать одновременно. Содержимое (ProfileDialog) вставляется
// как обычный виджет; прежнее при замене удаляется.
class SideColumn : public QWidget {
    Q_OBJECT
public:
    explicit SideColumn(QWidget *parent = nullptr);
    void showContent(QWidget *w);
    void closeColumn(bool animate = true);
    bool isOpen() const { return open_; }
signals:
    void closedColumn();                            // колонка полностью убрана (окно можно сузить обратно)
protected:
    void paintEvent(QPaintEvent *) override;
    void resizeEvent(QResizeEvent *) override;
private:
    QWidget *content_ = nullptr;
    QSize maskSize_;                       // размер и радиус, для которых сделана маска скругления содержимого
    int maskRad_ = -1;
    QPushButton *x_;
    QVariantAnimation *anim_;
    bool open_ = false;
    double t_ = 0;
    void apply();
    void layoutInner();
    void animateTo(double v);
};
