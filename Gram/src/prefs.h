#pragma once
#include <QJsonArray>
#include <QJsonObject>
#include <QMap>
#include <QObject>
#include <QSet>
#include <QString>

// Настройки и личные данные программы (на этом компьютере): оформление, «Призрак», черновики, заметки, скрытые чаты.
// У каждого профиля (--profile имя) свои — так живут несколько аккаунтов в разных окнах.
class Prefs : public QObject {
    Q_OBJECT
public:
    static Prefs &i();
    static void setProfile(const QString &name);       // до первого обращения к i()
    static QString profile();
    static bool validProfile(const QString &name);

    // приватность
    bool ghost() const { return ghost_; }              // «Призрак»: не читаем, не светимся «в сети»
    bool deferRead() const { return defer_; }          // не отмечать прочитанным само
    bool autoRead() const { return !ghost_ && !defer_; }
    // лёгкий режим и экономия
    bool profilePanel() const { return profPanel_; }   // левая панель профиля (ник, канал, информация, подарки)
    bool light() const { return light_; }              // без стекла и градиента, без фото профилей
    bool saveTraffic() const { return light_ || save_; }   // фото в переписке — по нажатию
    bool saveTrafficOnly() const { return save_; }
    // оформление
    QString accent() const { return accent_; }         // gold | violet | green | red или свой цвет «#RRGGBB»
    QString wall() const { return wall_; }             // фон переписки: ghost | night | dusk | forest | ocean | mono | «#RRGGBB» | «img:путь»
    int wallDim() const { return wallDim_; }           // затемнение фона 0–80 %
    int wallBlur() const { return wallBlur_; }         // размытие картинки-фона 0–100 %
    QString outColor() const { return out_; }          // цвет своих сообщений: accent | violet | green | blue | pink | «#RRGGBB»
    int bubbles() const { return bubbles_; }           // 0 стекло, 1 сплошные, 2 плоские
    int fontSize() const { return font_; }             // 0 мелкий, 1 обычный, 2 крупный
    int bg() const { return bg_; }                     // 0 «Призрак» (градиент), 1 ровный тёмный, 2 градиент с призраком
    int textPx() const { return textPx_; }             // 0 — по «Размеру текста», иначе 10–22 px (ползунок)
    int radius() const { return radius_; }             // скругление пузырей 0–20
    int round() const { return round_; }               // «круглость» всего интерфейса: 0 — квадратный, 100 — круглый (как задумано)
    int density() const { return density_; }           // 0 свободно, 1 плотно
    // сообщения и уведомления
    bool sendByEnter() const { return enter_; }        // Enter отправляет (Shift+Enter — новая строка); иначе Ctrl+Enter отправляет
    bool notify() const { return notify_; }            // всплывающие уведомления о новых сообщениях
    bool notifySound() const { return sound_; }
    bool notifyText() const { return text_; }          // показывать текст сообщения в уведомлении

    void setGhost(bool v);
    void setDeferRead(bool v);
    void setLight(bool v);
    void setProfilePanel(bool v);
    void setSaveTraffic(bool v);
    void setAccent(const QString &v);
    // темы: узор, градиент своих сообщений, свои цвета интерфейса (как «Создать тему» в Telegram)
    QString outColor2() const { return out2_; }        // второй цвет градиента своих сообщений («» — без градиента)
    QString pattern() const { return pattern_; }       // none | dots | stars | hearts | ghosts | grid | waves
    QString color(const QString &key) const { return colors_.value(key); }   // свой цвет: bg panel panel2 line text muted reply; «» — по умолчанию
    void setOutColor2(const QString &v);
    void setPattern(const QString &v);
    void setColor(const QString &key, const QString &hex);
    void resetColors();
    QJsonObject snapshot() const;                      // всё оформление одним объектом (для «Сохранить тему»)
    void applyTheme(const QJsonObject &t);             // применить тему целиком (одно обновление экрана)
    QJsonArray myThemes() const;
    void saveTheme(const QString &name);
    void deleteTheme(const QString &name);
    static bool validWall(const QString &v);
    void setWall(const QString &v);
    void setWallDim(int v);
    void setWallBlur(int v);
    void setOutColor(const QString &v);
    static bool isHexColor(const QString &v);
    static bool isGradKey(const QString &v);
    void setBubbles(int v);
    void setFontSize(int v);
    void setTextPx(int v);
    void setRadius(int v);
    void setRound(int v);
    void setBg(int v);
    void setDensity(int v);
    void setSendByEnter(bool v);
    void setNotify(bool v);
    void setNotifySound(bool v);
    void setNotifyText(bool v);

    // черновики и заметки
    QString draft(qint64 chat) const;
    void setDraft(qint64 chat, const QString &text);
    QString note(qint64 chat) const;
    void setNote(qint64 chat, const QString &text);
    bool hasNote(qint64 chat) const { return !note(chat).isEmpty(); }

    // скрытые чаты (по коду)
    bool hasCode() const;
    bool checkCode(const QString &code) const;
    void setCode(const QString &code);
    void clearCode();                                   // забыть код и вернуть все чаты в список
    bool isHidden(qint64 chat) const { return hidden_.contains(chat); }
    void setHidden(qint64 chat, bool hide);
    QSet<qint64> hidden() const { return hidden_; }
    bool revealed() const { return revealed_; }
    void setRevealed(bool v);
    bool chatVisible(qint64 chat) const { return !hidden_.contains(chat) || revealed_; }

signals:
    void changed();
    void themesChanged();
    void hiddenChanged();

private:
    explicit Prefs();
    static QString profile_;
    bool profPanel_ = true;
    bool ghost_ = false, defer_ = false, light_ = false, save_ = false, revealed_ = false;
    bool enter_ = true, notify_ = true, sound_ = true, text_ = true;
    QString accent_ = "gold", wall_ = "ghost", out_ = "accent", out2_, pattern_ = "none";
    QMap<QString, QString> colors_;
    int wallDim_ = 0, wallBlur_ = 0, round_ = 100;
    int bubbles_ = 0, font_ = 1, bg_ = 0, density_ = 0, textPx_ = 0, radius_ = 14;
    QSet<qint64> hidden_;
    QString group() const;
    void save();
};
