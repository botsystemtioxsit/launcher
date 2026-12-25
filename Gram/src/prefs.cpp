#include "prefs.h"
#include <QColor>
#include <QCryptographicHash>
#include <QRandomGenerator>
#include <QRegularExpression>
#include <QSettings>

QString Prefs::profile_ = "main";

bool Prefs::validProfile(const QString &n) {
    static const QRegularExpression re("^[A-Za-z0-9_-]{1,20}$");
    return re.match(n).hasMatch();
}

void Prefs::setProfile(const QString &name) { if (validProfile(name)) profile_ = name; }
QString Prefs::profile() { return profile_; }

Prefs &Prefs::i() {
    static Prefs p;
    return p;
}

QString Prefs::group() const { return "profile_" + profile_; }

Prefs::Prefs() {
    QSettings st;
    st.beginGroup(group());
    ghost_ = st.value("ghost", false).toBool();
    defer_ = st.value("defer", false).toBool();
    light_ = st.value("light", false).toBool();
    save_ = st.value("saveTraffic", false).toBool();
    accent_ = st.value("accent", "gold").toString();
    if (accent_ != "gold" && accent_ != "violet" && accent_ != "green" && accent_ != "red" && !isHexColor(accent_)) accent_ = "gold";
    wall_ = st.value("wall", "ghost").toString();
    static const QStringList walls = {"ghost", "night", "dusk", "forest", "ocean", "mono"};
    if (!walls.contains(wall_) && !isHexColor(wall_) && !wall_.startsWith("img:") && !isGradKey(wall_)) wall_ = "ghost";
    wallDim_ = qBound(0, st.value("wallDim", 0).toInt(), 80);
    wallBlur_ = qBound(0, st.value("wallBlur", 0).toInt(), 100);
    out_ = st.value("outColor", "accent").toString();
    static const QStringList outs = {"accent", "violet", "green", "blue", "pink"};
    if (!outs.contains(out_) && !isHexColor(out_)) out_ = "accent";
    bubbles_ = qBound(0, st.value("bubbles", 0).toInt(), 2);
    font_ = qBound(0, st.value("font", 1).toInt(), 2);
    bg_ = qBound(0, st.value("bg", 0).toInt(), 2);
    density_ = qBound(0, st.value("density", 0).toInt(), 1);
    textPx_ = qBound(0, st.value("textPx", 0).toInt(), 22);
    radius_ = qBound(0, st.value("radius", 14).toInt(), 20);
    round_ = qBound(0, st.value("round", 100).toInt(), 100);
    enter_ = st.value("sendByEnter", true).toBool();
    notify_ = st.value("notify", true).toBool();
    sound_ = st.value("notifySound", true).toBool();
    text_ = st.value("notifyText", true).toBool();
    for (const QString &s : st.value("hidden").toStringList()) hidden_.insert(s.toLongLong());
}

void Prefs::save() {
    QSettings st;
    st.beginGroup(group());
    st.setValue("ghost", ghost_);
    st.setValue("defer", defer_);
    st.setValue("light", light_);
    st.setValue("saveTraffic", save_);
    st.setValue("accent", accent_);
    st.setValue("wall", wall_);
    st.setValue("wallDim", wallDim_);
    st.setValue("wallBlur", wallBlur_);
    st.setValue("outColor", out_);
    st.setValue("bubbles", bubbles_);
    st.setValue("font", font_);
    st.setValue("bg", bg_);
    st.setValue("density", density_);
    st.setValue("textPx", textPx_);
    st.setValue("radius", radius_);
    st.setValue("round", round_);
    st.setValue("sendByEnter", enter_);
    st.setValue("notify", notify_);
    st.setValue("notifySound", sound_);
    st.setValue("notifyText", text_);
    QStringList h;
    for (qint64 id : hidden_) h << QString::number(id);
    st.setValue("hidden", h);
}

#define SETTER(Name, member, type) \
    void Prefs::Name(type v) { if (member == v) return; member = v; save(); emit changed(); }
SETTER(setGhost, ghost_, bool)
SETTER(setDeferRead, defer_, bool)
SETTER(setLight, light_, bool)
SETTER(setSaveTraffic, save_, bool)
SETTER(setBubbles, bubbles_, int)
SETTER(setTextPx, textPx_, int)
SETTER(setRadius, radius_, int)
SETTER(setRound, round_, int)
SETTER(setWallBlur, wallBlur_, int)
SETTER(setFontSize, font_, int)
SETTER(setBg, bg_, int)
SETTER(setDensity, density_, int)
SETTER(setSendByEnter, enter_, bool)
SETTER(setNotify, notify_, bool)
SETTER(setNotifySound, sound_, bool)
SETTER(setNotifyText, text_, bool)

bool Prefs::isHexColor(const QString &v) {
    return v.size() == 7 && v[0] == '#' && QColor(v).isValid();
}

bool Prefs::isGradKey(const QString &v) {       // «grad:#RRGGBB,#RRGGBB» — градиент из двух своих цветов
    if (!v.startsWith("grad:")) return false;
    const QStringList c = v.mid(5).split(',');
    return c.size() == 2 && isHexColor(c[0]) && isHexColor(c[1]);
}

void Prefs::setAccent(const QString &v) {
    if (v == accent_ || (v != "gold" && v != "violet" && v != "green" && v != "red" && !isHexColor(v))) return;
    accent_ = v;
    save();
    emit changed();
}

void Prefs::setWall(const QString &v) {
    static const QStringList walls = {"ghost", "night", "dusk", "forest", "ocean", "mono"};
    if (v == wall_ || (!walls.contains(v) && !isHexColor(v) && !isGradKey(v) && !(v.startsWith("img:") && v.size() > 4))) return;
    wall_ = v;
    save();
    emit changed();
}

void Prefs::setWallDim(int v) {
    v = qBound(0, v, 80);
    if (v == wallDim_) return;
    wallDim_ = v;
    save();
    emit changed();
}

void Prefs::setOutColor(const QString &v) {
    static const QStringList outs = {"accent", "violet", "green", "blue", "pink"};
    if (v == out_ || (!outs.contains(v) && !isHexColor(v))) return;
    out_ = v;
    save();
    emit changed();
}

QString Prefs::draft(qint64 chat) const {
    QSettings st;
    return st.value(group() + "/drafts/" + QString::number(chat)).toString();
}

void Prefs::setDraft(qint64 chat, const QString &text) {
    QSettings st;
    const QString k = group() + "/drafts/" + QString::number(chat);
    if (text.isEmpty()) st.remove(k); else st.setValue(k, text);
}

QString Prefs::note(qint64 chat) const {
    QSettings st;
    return st.value(group() + "/notes/" + QString::number(chat)).toString();
}

void Prefs::setNote(qint64 chat, const QString &text) {
    QSettings st;
    const QString k = group() + "/notes/" + QString::number(chat);
    if (text.trimmed().isEmpty()) st.remove(k); else st.setValue(k, text);
}

// Код хранится как «соль + много кругов SHA-256»: это прячет чат от посторонних глаз в программе,
// но не шифрует переписку на диске.
static QByteArray stretch(const QByteArray &salt, const QString &code) {
    QByteArray h = salt + code.toUtf8();
    for (int i = 0; i < 20000; ++i) h = QCryptographicHash::hash(h + salt, QCryptographicHash::Sha256);
    return h;
}

bool Prefs::hasCode() const {
    QSettings st;
    return !st.value(group() + "/code/hash").toString().isEmpty();
}

bool Prefs::checkCode(const QString &code) const {
    if (code.size() < 3) return false;
    QSettings st;
    const QByteArray salt = QByteArray::fromHex(st.value(group() + "/code/salt").toString().toLatin1());
    const QString want = st.value(group() + "/code/hash").toString();
    if (want.isEmpty() || salt.isEmpty()) return false;
    return QString::fromLatin1(stretch(salt, code).toHex()) == want;
}

void Prefs::setCode(const QString &code) {
    QByteArray salt(16, 0);
    for (char &c : salt) c = char(QRandomGenerator::system()->bounded(256));
    QSettings st;
    st.setValue(group() + "/code/salt", QString::fromLatin1(salt.toHex()));
    st.setValue(group() + "/code/hash", QString::fromLatin1(stretch(salt, code).toHex()));
}

void Prefs::clearCode() {
    QSettings st;
    st.remove(group() + "/code");
    hidden_.clear();
    revealed_ = false;
    save();
    emit hiddenChanged();
}

void Prefs::setHidden(qint64 chat, bool hide) {
    if (hide == hidden_.contains(chat)) return;
    if (hide) hidden_.insert(chat); else hidden_.remove(chat);
    save();
    emit hiddenChanged();
}

void Prefs::setRevealed(bool v) {
    if (revealed_ == v) return;
    revealed_ = v;
    emit hiddenChanged();
}
