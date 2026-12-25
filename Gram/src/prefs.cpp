#include "prefs.h"
#include <QColor>
#include <QJsonDocument>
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
    profPanel_ = st.value("profilePanel", true).toBool();
    save_ = st.value("saveTraffic", false).toBool();
    accent_ = st.value("accent", "gold").toString();
    if (accent_ != "gold" && accent_ != "violet" && accent_ != "green" && accent_ != "red" && !isHexColor(accent_)) accent_ = "gold";
    wall_ = st.value("wall", "ghost").toString();
    static const QStringList walls = {"ghost", "night", "dusk", "forest", "ocean", "mono"};
    if (!walls.contains(wall_) && !isHexColor(wall_) && !wall_.startsWith("img:") && !isGradKey(wall_)) wall_ = "ghost";
    wallDim_ = qBound(0, st.value("wallDim", 0).toInt(), 80);
    out2_ = st.value("outColor2", "").toString();
    if (!out2_.isEmpty() && !isHexColor(out2_)) out2_.clear();
    pattern_ = st.value("pattern", "none").toString();
    static const QStringList pats = {"none", "dots", "stars", "hearts", "ghosts", "grid", "waves"};
    if (!pats.contains(pattern_)) pattern_ = "none";
    {
        const QJsonObject co = QJsonDocument::fromJson(st.value("colors", "{}").toString().toUtf8()).object();
        static const QStringList keys = {"bg", "panel", "panel2", "line", "text", "muted", "reply"};
        for (const QString &k : keys) if (isHexColor(co.value(k).toString())) colors_[k] = co.value(k).toString();
    }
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
    st.setValue("profilePanel", profPanel_);
    st.setValue("saveTraffic", save_);
    st.setValue("accent", accent_);
    st.setValue("wall", wall_);
    st.setValue("wallDim", wallDim_);
    st.setValue("outColor2", out2_);
    st.setValue("pattern", pattern_);
    {
        QJsonObject co;
        for (auto it = colors_.begin(); it != colors_.end(); ++it) co[it.key()] = it.value();
        st.setValue("colors", QString::fromUtf8(QJsonDocument(co).toJson(QJsonDocument::Compact)));
    }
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
SETTER(setProfilePanel, profPanel_, bool)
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

bool Prefs::validWall(const QString &v) {
    static const QStringList walls = {"ghost", "night", "dusk", "forest", "ocean", "mono"};
    return walls.contains(v) || isHexColor(v) || isGradKey(v) || (v.startsWith("img:") && v.size() > 4);
}

void Prefs::setWall(const QString &v) {
    if (v == wall_ || !validWall(v)) return;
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

void Prefs::setOutColor2(const QString &v) {
    if (v == out2_ || (!v.isEmpty() && !isHexColor(v))) return;
    out2_ = v;
    save();
    emit changed();
}

void Prefs::setPattern(const QString &v) {
    static const QStringList pats = {"none", "dots", "stars", "hearts", "ghosts", "grid", "waves"};
    if (v == pattern_ || !pats.contains(v)) return;
    pattern_ = v;
    save();
    emit changed();
}

void Prefs::setColor(const QString &key, const QString &hex) {
    static const QStringList keys = {"bg", "panel", "panel2", "line", "text", "muted", "reply"};
    if (!keys.contains(key) || (!hex.isEmpty() && !isHexColor(hex)) || colors_.value(key) == hex) return;
    if (hex.isEmpty()) colors_.remove(key); else colors_[key] = hex;
    save();
    emit changed();
}

void Prefs::resetColors() {
    if (colors_.isEmpty()) return;
    colors_.clear();
    save();
    emit changed();
}

QJsonObject Prefs::snapshot() const {
    QJsonObject co;
    for (auto it = colors_.begin(); it != colors_.end(); ++it) co[it.key()] = it.value();
    return {{"wall", wall_}, {"wallDim", wallDim_}, {"wallBlur", wallBlur_}, {"accent", accent_}, {"out", out_}, {"out2", out2_},
            {"pattern", pattern_}, {"bubbles", bubbles_}, {"colors", co}};
}

void Prefs::applyTheme(const QJsonObject &t) {
    static const QStringList pats = {"none", "dots", "stars", "hearts", "ghosts", "grid", "waves"};
    static const QStringList outs = {"accent", "violet", "green", "blue", "pink"};
    static const QStringList keys = {"bg", "panel", "panel2", "line", "text", "muted", "reply"};
    const QString w = t.value("wall").toString("ghost");
    wall_ = validWall(w) ? w : "ghost";
    wallDim_ = qBound(0, t.value("wallDim").toInt(0), 80);
    wallBlur_ = qBound(0, t.value("wallBlur").toInt(0), 100);
    const QString a = t.value("accent").toString("gold");
    accent_ = (a == "gold" || a == "violet" || a == "green" || a == "red" || isHexColor(a)) ? a : "gold";
    const QString o = t.value("out").toString("accent");
    out_ = (outs.contains(o) || isHexColor(o)) ? o : "accent";
    const QString o2 = t.value("out2").toString();
    out2_ = isHexColor(o2) ? o2 : QString();
    const QString pt = t.value("pattern").toString("none");
    pattern_ = pats.contains(pt) ? pt : "none";
    if (t.contains("bubbles")) bubbles_ = qBound(0, t.value("bubbles").toInt(0), 2);
    colors_.clear();
    const QJsonObject co = t.value("colors").toObject();
    for (const QString &k : keys) if (isHexColor(co.value(k).toString())) colors_[k] = co.value(k).toString();
    save();
    emit changed();
}

QJsonArray Prefs::myThemes() const {
    QSettings st;
    st.beginGroup(group());
    return QJsonDocument::fromJson(st.value("themes", "[]").toString().toUtf8()).array();
}

void Prefs::saveTheme(const QString &nameIn) {
    const QString name = nameIn.simplified().left(30);
    if (name.isEmpty()) return;
    QJsonArray out;
    for (const QJsonValue &v : myThemes()) if (v.toObject().value("name").toString() != name) out.append(v);
    QJsonObject t = snapshot();
    t["name"] = name;
    out.prepend(t);
    while (out.size() > 24) out.removeLast();
    QSettings st;
    st.beginGroup(group());
    st.setValue("themes", QString::fromUtf8(QJsonDocument(out).toJson(QJsonDocument::Compact)));
    emit themesChanged();
}

void Prefs::deleteTheme(const QString &name) {
    QJsonArray out;
    for (const QJsonValue &v : myThemes()) if (v.toObject().value("name").toString() != name) out.append(v);
    QSettings st;
    st.beginGroup(group());
    st.setValue("themes", QString::fromUtf8(QJsonDocument(out).toJson(QJsonDocument::Compact)));
    emit themesChanged();
}
