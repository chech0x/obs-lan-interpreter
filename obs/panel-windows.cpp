#include "panel-windows.h"
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <QApplication>
#include <QClipboard>
#include <QDir>
#include <QFile>
#include <QImage>
#include <QImageReader>
#include <QPixmap>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QPointer>
#include <QPushButton>
#include <QRegularExpression>
#include <QThread>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>

namespace {
constexpr char dockId[] = "obs_lan_interpreter_radio";

QByteArray readBounded(const QDir &directory, const QString &name, qsizetype max)
{
    QFile file(directory.filePath(name));
    if (!file.open(QIODevice::ReadOnly) || file.size() < 1 || file.size() > max)
        return {};
    const QByteArray data = file.read(max+1);
    return data.size()<=max ? data : QByteArray();
}

QJsonObject state(const QDir &dir, const QString &name)
{
    return QJsonDocument::fromJson(readBounded(dir,name,4096)).object();
}

QString validatedLink(const QByteArray &data)
{
    const auto text=QString::fromLatin1(data).trimmed();
    static const QRegularExpression pattern(
        R"(^http://([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3}):([0-9]{1,5})/\?key=[0-9a-f]{32}$)");
    const auto match=pattern.match(text);
    if (!match.hasMatch()) return {};
    int oct[4]={};
    for (int i=0; i<4; ++i) {
        oct[i]=match.captured(i+1).toInt();
        if (oct[i]>255 || (match.captured(i+1).size()>1 && match.captured(i+1).at(0)==QChar('0')))
            return {};
    }
    if (!(oct[0]==10 || (oct[0]==172 && oct[1]>=16 && oct[1]<=31) ||
        (oct[0]==192 && oct[1]==168))) return {};
    int port=match.captured(5).toInt();
    return port>=1 && port<=65535 && QUrl(text).isValid() ? text : QString();
}

bool publicRadio(const QDir &directory)
{
    const QJsonDocument doc=QJsonDocument::fromJson(readBounded(directory,"settings.json",8192));
    if (!doc.isObject()) return false; // match Rust: missing or invalid settings fail closed
    const auto obj=doc.object();
    return !obj.contains("fixed_lan_access") || obj.value("fixed_lan_access").toString()=="radio-overlays";
}

QString modelName(const QString &active)
{
    if (active=="base") return QStringLiteral("Base");
    if (active=="small") return QStringLiteral("Small");
    if (active=="small-q5_1") return QStringLiteral("Small (Q5)");
    if (active=="medium-q5_0") return QStringLiteral("Medium (Q5)");
    if (active=="large-v3-q5_0") return QStringLiteral("Large v3 (Q5)");
    return {};
}

class InterpreterDock : public QWidget {
    QLabel *radio, *model, *qr, *feedback;
    QLineEdit *link;
    QPushButton *copy;
    QTimer timer;
    QString currentLink;
    QByteArray displayedQr;
public:
    InterpreterDock() {
        auto *layout=new QVBoxLayout(this);
        auto *title=new QLabel(QStringLiteral("Radio local · OBS LAN Interpreter"));
        radio=new QLabel;
        radio->setObjectName(QStringLiteral("listen-status"));
        radio->setWordWrap(true);
        model=new QLabel;
        model->setObjectName(QStringLiteral("listen-model"));
        model->setWordWrap(true);
        qr=new QLabel;
        qr->setObjectName(QStringLiteral("listen-qr"));
        qr->setAlignment(Qt::AlignCenter);
        qr->setMinimumSize(170,170);
        qr->setAccessibleName(QStringLiteral("Código QR de escucha"));
        feedback=new QLabel(QStringLiteral("El enlace y el QR dan acceso a la escucha."));
        feedback->setWordWrap(true);
        link=new QLineEdit;
        link->setObjectName(QStringLiteral("listen-link"));
        link->setReadOnly(true);
        auto *label=new QLabel(QStringLiteral("Enlace de escucha por IP"));
        label->setBuddy(link);
        copy=new QPushButton(QStringLiteral("Copiar enlace de escucha"));
        copy->setObjectName(QStringLiteral("listen-copy"));
        for (QLabel *entry : {title,radio,model,label,feedback}) entry->setTextFormat(Qt::PlainText);
        for (QWidget *entry : {static_cast<QWidget *>(title),static_cast<QWidget *>(radio),
             static_cast<QWidget *>(model),static_cast<QWidget *>(qr),static_cast<QWidget *>(label),
             static_cast<QWidget *>(link),static_cast<QWidget *>(copy),static_cast<QWidget *>(feedback)})
            layout->addWidget(entry);
        QObject::connect(copy,&QPushButton::clicked,this,[this]{
            refresh();
            if (!currentLink.isEmpty()) {
                QApplication::clipboard()->setText(currentLink);
                feedback->setText(QStringLiteral("Enlace copiado. Compártelo solo con tu audiencia."));
            }
        });
        QObject::connect(&timer,&QTimer::timeout,this,[this]{refresh();});
        timer.start(500);
        refresh();
    }

    void refresh() {
        wchar_t path[2048]={};
        const bool running=lan_windows_private_dir(path,2048);
        const QDir dir(running ? QString::fromWCharArray(path) : QString());
        const auto phase=running ? state(dir,"radio.json").value("state").toString() : QString();
        const auto readiness=running ? state(dir,"runtime.json").value("state").toString() : QString();
        const auto speech=running ? state(dir,"model.json") : QJsonObject();
        model->setText(modelName(speech.value("active").toString()).isEmpty()
            ? QStringLiteral("Whisper: aún no hay un modelo activo")
            : QStringLiteral("Whisper activo: %1").arg(modelName(speech.value("active").toString())));
        if (phase=="ready") radio->setText(QStringLiteral("Radio activa"));
        else if (phase=="recovering") radio->setText(QStringLiteral("Radio: reconectando en el mismo enlace"));
        else if (phase=="occupied") radio->setText(QStringLiteral("Radio: puerto ocupado"));
        else if (phase=="no-network") radio->setText(QStringLiteral("Radio: sin red local"));
        else if (phase=="voice-error" || phase=="unavailable" || readiness=="error")
            radio->setText(QStringLiteral("Radio: no se pudo iniciar"));
        else if (phase=="preparing-voice") radio->setText(QStringLiteral("Radio: preparando la voz inglesa"));
        else if (readiness=="downloading") radio->setText(QStringLiteral("Radio: descargando componentes locales"));
        else if (running && phase!="stopped") radio->setText(QStringLiteral("Radio: iniciando"));
        else radio->setText(QStringLiteral("Radio inactiva. Agrega el filtro LAN Interpreter a tu fuente de audio."));

        const bool publicLink=publicRadio(dir);
        QString nextLink=phase=="ready" ? validatedLink(readBounded(dir,"listen-url",512)) : QString();
        if (publicLink && !nextLink.isEmpty()) nextLink.truncate(nextLink.indexOf('?'));
        if (nextLink != currentLink) {
            currentLink=nextLink;
            link->setText(currentLink);
        }
        copy->setEnabled(!currentLink.isEmpty());
        if (currentLink.isEmpty()) feedback->setText(QStringLiteral("El enlace aparece cuando la radio esté lista."));
        else if (publicLink) feedback->setText(QStringLiteral("Sin clave: cualquiera en esta red puede escuchar."));
        else feedback->setText(QStringLiteral("El enlace y el QR privados dan acceso a la escucha."));
        const QByteArray nextQr=currentLink.isEmpty() ? QByteArray() :
            readBounded(dir,publicLink?"qr-public.png":"qr.png",256*1024);
        if (nextQr!=displayedQr) {
            displayedQr=nextQr;
            qr->clear();
            if (!nextQr.isEmpty()) {
                QImage bitmap=QImage::fromData(nextQr,"PNG");
                if (!bitmap.isNull() && bitmap.width()<=1024 && bitmap.height()<=1024)
                    qr->setPixmap(QPixmap::fromImage(bitmap).scaled(168,168,Qt::KeepAspectRatio,Qt::FastTransformation));
            }
        }
    }
};

using AddDock = bool (__cdecl *)(const char *, const char *, void *);
using RemoveDock = void (__cdecl *)(const char *);
using MainWindow = void *(__cdecl *)();
QPointer<QWidget> activeDock;
RemoveDock removeDock=nullptr;
}

QWidget *lan_windows_make_dock() { return new InterpreterDock; }
void lan_windows_refresh_dock(QWidget *widget) { static_cast<InterpreterDock*>(widget)->refresh(); }

extern "C" void lan_windows_panel_install(void)
{
    if (activeDock || !qobject_cast<QApplication*>(QCoreApplication::instance()) ||
        QThread::currentThread()!=QCoreApplication::instance()->thread()) return;
    auto module=GetModuleHandleW(L"obs-frontend-api.dll");
    if (!module) return;
    auto add=reinterpret_cast<AddDock>(GetProcAddress(module,"obs_frontend_add_dock_by_id"));
    auto remove=reinterpret_cast<RemoveDock>(GetProcAddress(module,"obs_frontend_remove_dock"));
    auto main=reinterpret_cast<MainWindow>(GetProcAddress(module,"obs_frontend_get_main_window"));
    if (!add || !remove || !main || !main()) return;
    QWidget *dock=lan_windows_make_dock();
    if (!add(dockId,"OBS LAN Interpreter",dock)) {
        delete dock;
        return;
    }
    activeDock=dock;
    removeDock=remove;
}

extern "C" void lan_windows_panel_remove(void)
{
    if (removeDock && activeDock) removeDock(dockId);
    if (activeDock) delete activeDock.data();
    activeDock.clear();
    removeDock=nullptr;
}
