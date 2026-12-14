#include "panel-activity-labels.h"
#include "transcript-controls.h"
#include <cstddef>
#include <dlfcn.h>
#include <sys/syslimits.h>

extern "C" bool lan_macos_private_dir(char *, std::size_t);

#include <QApplication>
#include <QCheckBox>
#include <QDockWidget>
#include <QFont>
#include <QSettings>
#include <atomic>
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
#include <QScrollArea>
#include <QProgressBar>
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
    static const QRegularExpression local(
        R"(^http://[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.local:([0-9]{1,5})/\?key=[0-9a-f]{32}$)");
    const auto localMatch=local.match(text);
    if (localMatch.hasMatch()) {
        const int port=localMatch.captured(1).toInt();
        return port>=1 && port<=65535 && QUrl(text).isValid() ? text : QString();
    }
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
    QLabel *radio, *model, *acceleration, *translator, *silero, *qr, *feedback;
    QLineEdit *link;
    QPushButton *copy, *copyIp;
    QProgressBar *argosProgress, *smartProgress;
    QLabel *smartTurn;
    QCheckBox *pin;
    QTimer timer;
    TranscriptControls transcripts;
    QString currentLink, ipLink;
    QByteArray displayedQr;
public:
    InterpreterDock() {
        setObjectName(QStringLiteral("interpreter-radio-panel"));
        setMinimumSize(304,360);
        setAutoFillBackground(true);
        QPalette panelPalette=palette();
        panelPalette.setColor(QPalette::Window,QColor("#151934"));
        panelPalette.setColor(QPalette::WindowText,QColor("#f7f8ff"));
        setPalette(panelPalette);
        setStyleSheet(QStringLiteral(
            "QWidget#interpreter-radio-panel, QScrollArea#interpreter-panel-scroll, QWidget#interpreter-panel-content"
            " { background:#151934; color:#f7f8ff; }"
            "QWidget#interpreter-radio-panel QLabel { color:#f7f8ff; background:transparent; }"
            "QWidget#interpreter-radio-panel QLabel#listen-qr { background:white; border-radius:4px; }"
            "QWidget#interpreter-radio-panel QLabel#listen-hint, QWidget#interpreter-radio-panel QLabel#listen-feedback { color:#cbd1ed; }"
            "QWidget#interpreter-radio-panel QCheckBox { color:#f7f8ff; }"
            "QWidget#interpreter-radio-panel QLineEdit { color:#f7f8ff; background:#151934; border:0; padding:2px; }"
            "QWidget#interpreter-radio-panel QPushButton { color:#151934; background:#f7f8ff; border:0; border-radius:3px; padding:8px; }"
            "QWidget#interpreter-radio-panel QPushButton:hover { background:#e0e6ff; }"
             "QWidget#interpreter-radio-panel QPushButton:disabled { background:#a8b0cc; color:#434a68; }"
            "QWidget#interpreter-radio-panel QPushButton#transcript-start:enabled { background:#9cf1bf; color:#151934; }"
            "QWidget#interpreter-radio-panel QPushButton#transcript-start:enabled:hover { background:#b7f7d0; }"
            "QWidget#interpreter-radio-panel QPushButton#transcript-stop:enabled { background:#ffafae; color:#151934; }"
            "QWidget#interpreter-radio-panel QPushButton#transcript-stop:enabled:hover { background:#ffc8c7; }"));
        auto *outer=new QVBoxLayout(this);
        outer->setContentsMargins(0,0,0,0);
        auto *scroll=new QScrollArea(this);
        scroll->setObjectName(QStringLiteral("interpreter-panel-scroll"));
        scroll->setFrameShape(QFrame::NoFrame);
        scroll->setWidgetResizable(true);
        scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        auto *content=new QWidget;
        content->setObjectName(QStringLiteral("interpreter-panel-content"));
        auto *layout=new QVBoxLayout(content);
        layout->setSizeConstraint(QLayout::SetMinimumSize);
        scroll->setWidget(content);
        outer->addWidget(scroll);
        layout->setContentsMargins(17,18,17,16);
        layout->setSpacing(7);
        auto *title=new QLabel(QStringLiteral("Panel de radio local"));
        title->setObjectName(QStringLiteral("radio-panel-title"));
        QFont big=title->font();big.setPointSize(18);title->setFont(big);
        radio=new QLabel;
        radio->setObjectName(QStringLiteral("listen-status"));
        QFont statusFont=radio->font();statusFont.setPointSize(13);radio->setFont(statusFont);
        radio->setWordWrap(true);
        model=new QLabel;
        model->setObjectName(QStringLiteral("listen-model"));
        QFont modelFont=model->font();modelFont.setPointSize(12);model->setFont(modelFont);
        model->setWordWrap(true);
        acceleration=new QLabel;
        acceleration->setObjectName(QStringLiteral("listen-acceleration"));
        translator=new QLabel;
        translator->setObjectName(QStringLiteral("listen-translator"));
        silero=new QLabel;
        silero->setObjectName(QStringLiteral("listen-silero"));
        for (auto *label : {acceleration,translator,silero}) {
            label->setWordWrap(true);
            label->setTextFormat(Qt::PlainText);
            label->setAlignment(Qt::AlignCenter);
        }
        qr=new QLabel;
        qr->setObjectName(QStringLiteral("listen-qr"));
        qr->setAlignment(Qt::AlignCenter);
        qr->setFixedSize(216,216);
        qr->setAccessibleName(QStringLiteral("Código QR de escucha"));
        feedback=new QLabel;
        feedback->setObjectName(QStringLiteral("listen-feedback"));
        feedback->setWordWrap(true);
        auto *hint=new QLabel(QStringLiteral("Escanea el QR desde la misma red Wi-Fi."));
        hint->setObjectName(QStringLiteral("listen-hint"));hint->setWordWrap(true);
        link=new QLineEdit;
        link->setObjectName(QStringLiteral("listen-link"));
        link->setAccessibleName(QStringLiteral("Enlace de escucha por Bonjour"));
        link->setAlignment(Qt::AlignCenter);
        link->setReadOnly(true);
        copy=new QPushButton(QStringLiteral("Copiar enlace de escucha"));
        copy->setObjectName(QStringLiteral("listen-copy"));
        copy->setMinimumHeight(33);
        copyIp=new QPushButton(QStringLiteral("Copiar enlace por IP"));
        copyIp->setObjectName(QStringLiteral("listen-copy-ip"));
        argosProgress=new QProgressBar;
        argosProgress->setObjectName(QStringLiteral("argos-download-progress"));
        argosProgress->setAccessibleName(QStringLiteral("Progreso de descarga de Argos"));
        argosProgress->hide();
        smartTurn=new QLabel(QStringLiteral("Smart Turn: desactivado"));
        smartTurn->setObjectName(QStringLiteral("listen-smart-turn"));
        smartTurn->setAccessibleName(QStringLiteral("Estado de Smart Turn"));
        smartTurn->setTextFormat(Qt::PlainText);
        smartTurn->setAlignment(Qt::AlignCenter);
        smartTurn->setWordWrap(true);
        smartProgress=new QProgressBar;
        smartProgress->setObjectName(QStringLiteral("smart-turn-preparing"));
        smartProgress->setAccessibleName(QStringLiteral("Preparando Smart Turn"));
        smartProgress->setRange(0,0);
        smartProgress->setTextVisible(false);
        smartProgress->hide();
        pin=new QCheckBox(QStringLiteral("Siempre encima"));
        pin->setObjectName(QStringLiteral("listen-topmost"));
        QSettings prefs(QSettings::IniFormat,QSettings::UserScope,"OBS LAN Interpreter","Radio Dock");
        pin->setChecked(prefs.value("alwaysOnTop",true).toBool());
        for (QLabel *entry : {title,radio,model,hint,feedback}){
            entry->setTextFormat(Qt::PlainText);entry->setAlignment(Qt::AlignCenter);
        }
        layout->addWidget(title);layout->addWidget(radio);layout->addWidget(model);
        layout->addWidget(acceleration);layout->addWidget(translator);layout->addWidget(silero);
        layout->addWidget(argosProgress);
        layout->addWidget(smartTurn);layout->addWidget(smartProgress);
        layout->addSpacing(7);
        layout->addWidget(qr,0,Qt::AlignHCenter);layout->addWidget(link);
        layout->addWidget(hint);layout->addWidget(feedback);layout->addWidget(copy);layout->addWidget(copyIp);layout->addWidget(pin);
        transcripts.addTo(layout, content);
        layout->addStretch();
        QObject::connect(pin,&QCheckBox::toggled,this,[this](bool enabled){
            QSettings prefs(QSettings::IniFormat,QSettings::UserScope,"OBS LAN Interpreter","Radio Dock");
            prefs.setValue("alwaysOnTop",enabled);
            applyTopmost();
        });
        QObject::connect(copy,&QPushButton::clicked,this,[this]{
            refresh();
            if (!currentLink.isEmpty()) {
                QApplication::clipboard()->setText(currentLink);
                feedback->setText(QStringLiteral("Enlace de escucha copiado."));
            }
        });
        QObject::connect(copyIp,&QPushButton::clicked,this,[this]{
            refresh();
            if (!ipLink.isEmpty()) {
                QApplication::clipboard()->setText(ipLink);
                feedback->setText(QStringLiteral("Enlace por IP copiado."));
            }
        });
        QObject::connect(&timer,&QTimer::timeout,this,[this]{refresh();});
        timer.start(500);
        refresh();
    }

    QSize sizeHint() const override { return QSize(330,680); }
    void applyTopmost(){
        auto *dock=qobject_cast<QDockWidget*>(parentWidget());
        if(!dock||!dock->isFloating()||dock->windowFlags().testFlag(Qt::WindowStaysOnTopHint)==pin->isChecked())return;
        const bool visible=dock->isVisible();
        dock->setAttribute(Qt::WA_ShowWithoutActivating,true);
        dock->setWindowFlag(Qt::WindowStaysOnTopHint,pin->isChecked());
        if(visible)dock->show();
    }


    void refresh() {
        char path[PATH_MAX]={};
        const bool running=lan_macos_private_dir(path,sizeof path);
        const QDir dir(running ? QFile::decodeName(path) : QString());
        transcripts.refresh(dir, running);
        const auto phase=running ? state(dir,"radio.json").value("state").toString() : QString();
        const auto readiness=running ? state(dir,"runtime.json").value("state").toString() : QString();
        const auto speech=running ? state(dir,"model.json") : QJsonObject();
        const auto worker=running ? state(dir,"worker-status.json") : QJsonObject();
        const auto prefs=running ? state(dir,"settings.json") : QJsonObject();
        const auto rows=InterpreterStatus::describe(phase=="ready",speech,worker,prefs);
        InterpreterStatus::apply(acceleration,rows.acceleration);
        InterpreterStatus::apply(translator,rows.translator);
        InterpreterStatus::apply(silero,rows.noise);
        const bool smartEnabled=prefs.value("experimental_smart_turn").toBool(false);
        const auto smart=running ? state(dir,"smart-turn.json") : QJsonObject();
        const auto smartPhase=smart.value("state").toString();
        const bool smartLoading=smartEnabled && smartPhase!="ready" && smartPhase!="unavailable";
        smartTurn->setText(!smartEnabled ? QStringLiteral("Smart Turn: desactivado")
            : smartPhase=="ready" ? QStringLiteral("Smart Turn: activo · CPU")
            : smartPhase=="unavailable" ? QStringLiteral("Smart Turn: no disponible · respaldo de 600 ms")
            : QStringLiteral("Preparando Smart Turn…"));
        smartProgress->setVisible(smartLoading);
        const auto currentModel=modelName(speech.value("active").toString());
        const auto waitingModel=modelName(speech.value("model").toString());
        const auto modelPhase=speech.value("state").toString();
        if (modelPhase=="loading" && !waitingModel.isEmpty())
            model->setText(QStringLiteral("Cargando Whisper %1…").arg(waitingModel));
        else if (modelPhase=="downloading" && !waitingModel.isEmpty())
            model->setText(currentModel.isEmpty()
                ? QStringLiteral("Descargando Whisper %1…").arg(waitingModel)
                : QStringLiteral("Whisper %1 activo · descargando %2").arg(currentModel,waitingModel));
        else
            model->setText(currentModel.isEmpty()
                ? QStringLiteral("Whisper: aún no hay un modelo activo")
                : QStringLiteral("Whisper %1 activo").arg(currentModel));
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

        const char *tone=phase=="ready"?"#9cf1bf":
            (phase=="recovering"||phase=="starting"||phase=="preparing-voice"||readiness=="downloading")?"#fce08a":"#ffafae";
        radio->setStyleSheet(QStringLiteral("color:%1").arg(QString::fromLatin1(tone)));
        const auto argos=running ? state(dir,"argos.json").value("state").toString() : QString();
        argosProgress->setVisible(argos=="downloading");
        if (argos=="downloading") {
            const auto progress=state(dir,"argos-progress.json");
            const qint64 total=progress.value("total").toInteger();
            const qint64 count=progress.value("bytes").toInteger();
            if (total>0 && count>=0 && count<=total) {
                argosProgress->setRange(0,100);
                argosProgress->setValue(int(100.0*count/total));
                argosProgress->setFormat(QStringLiteral("Argos %p% · %1 / %2 MB")
                    .arg(count/1000000).arg(total/1000000));
            } else {
                argosProgress->setRange(0,100);
                argosProgress->setValue(0);
                const auto step=progress.value("phase").toString();
                argosProgress->setFormat(step=="checksum" || step=="validating" ?
                    QStringLiteral("Verificando Argos…") : step=="extracting" ?
                    QStringLiteral("Extrayendo Argos…") : QStringLiteral("Preparando Argos…"));
            }
        }
        const bool publicLink=running && publicRadio(dir);
        QString nextLink=phase=="ready" ? validatedLink(readBounded(dir,"listen-url",512)) : QString();
        if (publicLink && !nextLink.isEmpty()) nextLink.truncate(nextLink.indexOf('?'));
        if (nextLink != currentLink) {
            currentLink=nextLink;
            link->setText(currentLink);
        }
        ipLink=phase=="ready" ? validatedLink(readBounded(dir,"listen-ip",512)) : QString();
        if (publicLink && !ipLink.isEmpty()) ipLink.truncate(ipLink.indexOf('?'));
        copyIp->setEnabled(!ipLink.isEmpty());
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
                    qr->setPixmap(QPixmap::fromImage(bitmap).scaled(216,216,Qt::KeepAspectRatio,Qt::FastTransformation));
            }
        }
    }
};

using AddDock = bool (*)(const char *, const char *, void *);
using RemoveDock = void (*)(const char *);
using MainWindow = void *(*)();
QPointer<QWidget> activeDock;
RemoveDock removeDock=nullptr;
QPointer<QTimer> frontendPoll;
std::atomic_bool activated{false};
bool presented=false;

// On macOS, clicking the Dock can reactivate the floating tool window alone.
bool shouldRaiseMain(QWidget *host, QDockWidget *tool, QWidget *active,
                     QWidget *modal, Qt::ApplicationState state)
{
    if (state != Qt::ApplicationActive || modal || !host || !tool ||
        !tool->isFloating() || !tool->isVisible() || !host->isVisible() ||
        host->isMinimized())
        return false;
    // Respect other OBS windows and dialogs when macOS already picked one.
    return !active || active == host || active->window() == tool;
}

void registerDock()
{
    if(activeDock)return;
    auto add=reinterpret_cast<AddDock>(dlsym(RTLD_DEFAULT,"obs_frontend_add_dock_by_id"));
    auto remove=reinterpret_cast<RemoveDock>(dlsym(RTLD_DEFAULT,"obs_frontend_remove_dock"));
    auto main=reinterpret_cast<MainWindow>(dlsym(RTLD_DEFAULT,"obs_frontend_get_main_window"));
    if (!add || !remove || !main || !main()) return;
    auto *dock=new InterpreterDock;
    if (!add(dockId,"OBS LAN Interpreter",dock)) {
        delete dock;
        return;
    }
    activeDock=dock;
    removeDock=remove;
    const QPointer<QWidget> host(static_cast<QWidget*>(main()));
    QObject::connect(qApp,&QGuiApplication::applicationStateChanged,dock,[dock,host](Qt::ApplicationState state){
        if (state != Qt::ApplicationActive)
            return;
        // Wait for Cocoa to finish deciding which window to restore.
        QTimer::singleShot(50,dock,[dock,host]{
            auto *tool=qobject_cast<QDockWidget*>(dock->parentWidget());
            if (!shouldRaiseMain(host,tool,QApplication::activeWindow(),QApplication::activeModalWidget(),
                                 QGuiApplication::applicationState()))
                return;
            host->raise();
            host->activateWindow();
        });
    });
    if(auto *frame=qobject_cast<QDockWidget*>(dock->parentWidget())){
        QObject::connect(frame,&QDockWidget::topLevelChanged,dock,[dock](bool floating){
            if(floating)QTimer::singleShot(0,dock,[dock]{dock->applyTopmost();});
        });
    }
}
}

static bool lan_macos_present_once(QWidget *widget,bool activated,bool &wasShown)
{
    if(!activated||wasShown||!widget)return false;
    auto *frame=qobject_cast<QDockWidget*>(widget->parentWidget());
    auto *host=frame ? frame->parentWidget() : nullptr;
    if(!frame||!host||!host->isVisible())return false;
    wasShown=true; // Set before Qt can signal window changes or the user can dismiss.
    frame->setAttribute(Qt::WA_ShowWithoutActivating,true);
    frame->setFloating(true);
    auto *panel=static_cast<InterpreterDock*>(widget);
    panel->applyTopmost();
    frame->resize(330,705);
    frame->show();
    return true;
}

extern "C" void lan_macos_panel_request_open(void)
{
    activated.store(true,std::memory_order_release);
}

extern "C" void lan_macos_panel_install(void)
{
    if(frontendPoll || !qobject_cast<QApplication*>(QCoreApplication::instance()) ||
        QThread::currentThread()!=QCoreApplication::instance()->thread())return;
    auto *timer=new QTimer(QCoreApplication::instance());
    frontendPoll=timer;
    QObject::connect(timer,&QTimer::timeout,timer,[timer]{
        registerDock();
        if(lan_macos_present_once(activeDock,activated.load(std::memory_order_acquire),presented))
            timer->stop();
    });
    registerDock();
    timer->start(150);
}

extern "C" void lan_macos_panel_remove(void)
{
    if(frontendPoll)delete frontendPoll.data();
    frontendPoll.clear();
    activated.store(false,std::memory_order_release);
    presented=false;
    if (removeDock && activeDock) removeDock(dockId);
    // The successful add transfers ownership to the OBS frontend.
    activeDock.clear();
    removeDock=nullptr;
}
