#include "panel-windows.h"
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <QApplication>
#include <QClipboard>
#include <QCheckBox>
#include <QSettings>
#include <QDockWidget>
#include <QFile>
#include <QImage>
#include <QLineEdit>
#include <QMainWindow>
#include <QPushButton>
#include <QScrollArea>
#include <QProgressBar>
#include <QLabel>
#include <QPixmap>
#include <QTemporaryDir>
#include <QStandardPaths>
#include <QJsonDocument>
#include <QJsonObject>
#include <QDir>
#include <cstdio>
#include <cstdlib>
#include <cwchar>
#include <string>

static std::wstring radio_dir;
extern "C" bool lan_windows_private_dir(wchar_t *out, size_t cap)
{
    return !radio_dir.empty() && wcscpy_s(out, cap, radio_dir.c_str()) == 0;
}
static void put(const QString &path, const QByteArray &value)
{
    QFile file(path);
    if (!file.open(QIODevice::WriteOnly) || file.write(value) != value.size()) std::abort();
}
int main(int argc, char **argv)
{
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    qInstallMessageHandler([](QtMsgType, const QMessageLogContext &, const QString &text){
        std::fprintf(stderr,"%s\n",text.toLocal8Bit().constData());
    });
    if (qEnvironmentVariable("QT_QPA_PLATFORM") != "minimal") return 11;
    QApplication app(argc, argv);
    QTemporaryDir work;
    if (!work.isValid()) return 1;

    QMainWindow main;
    QDockWidget dock("OBS LAN Interpreter", &main);
    QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,work.path());
    QWidget *panel = lan_windows_make_dock();
    auto *heading=panel->findChild<QLabel*>("radio-panel-title");
    auto *pin=panel->findChild<QCheckBox*>("listen-topmost");
    if (!heading || heading->text()!="Panel de radio local" || !pin || !pin->isChecked() ||
        panel->palette().color(QPalette::Window)!=QColor("#151934")) return 17;
    dock.setWidget(panel);
    main.addDockWidget(Qt::RightDockWidgetArea, &dock);
    auto *copy = panel->findChild<QPushButton*>("listen-copy");
    auto *link = panel->findChild<QLineEdit*>("listen-link");
    auto *fallback = panel->findChild<QLineEdit*>("listen-ip");
    auto *qr = panel->findChild<QLabel*>("listen-qr");
    auto *model = panel->findChild<QLabel*>("listen-model");
    auto *status = panel->findChild<QLabel*>("listen-status");
    if (!copy || !link || !fallback || !qr || !model || !status || copy->isEnabled() || !link->text().isEmpty()) return 2;
    lan_windows_refresh_dock(panel);
    if (!status->text().contains("inactiva", Qt::CaseInsensitive)) return 4;
    radio_dir = QDir::toNativeSeparators(work.path()).toStdWString();
    auto *accel=panel->findChild<QLabel*>("listen-acceleration");
    auto *engine=panel->findChild<QLabel*>("listen-translator");
    auto *noise=panel->findChild<QLabel*>("listen-silero");
    if (!accel || !engine || !noise || noise->toolTip().isEmpty()) return 26;
    put(work.filePath("model.json"), R"({"state":"ready","active":"base","backend":"cuda"})");
    put(work.filePath("worker-status.json"), R"({"engine":"argos","silero":"active"})");
    put(work.filePath("settings.json"), R"({"fixed_lan_access":"key","translation_engine":"argos","experimental_silero":true})");
    put(work.filePath("radio.json"), R"({"state":"ready"})");
    put(work.filePath("listen-ip"), "http://192.168.1.8:8765/?key=0123456789abcdef0123456789abcdef\n");
    put(work.filePath("listen-url"), "http://fixture.local:8765/?key=0123456789abcdef0123456789abcdef\n");
    auto *recordStart=panel->findChild<QPushButton*>("transcript-start");
    auto *recordStop=panel->findChild<QPushButton*>("transcript-stop");
    if (!recordStart || !recordStop || recordStart->isEnabled() || recordStop->isEnabled()) return 34;
    put(work.filePath("transcript-status.json"), R"({"state":"idle"})");
    lan_windows_refresh_dock(panel);
    if (!recordStart->isEnabled() || recordStop->isEnabled()) return 35;
    const auto doc=QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation);
    const auto readCommand=[&]{
        QFile file(work.filePath("transcript-request.json"));
        if (!file.open(QIODevice::ReadOnly)) return QJsonObject();
        return QJsonDocument::fromJson(file.readAll()).object();
    };
    if (QDir(doc).exists() && !doc.isEmpty()) {
        recordStart->click();
        const auto cmd=readCommand();
        if (cmd.value("action")!="start" || cmd.value("documents")!=doc ||
            cmd.value("stamp").toString().size()!=19 || cmd.value("id").toString().size()!=32) return 36;
        put(work.filePath("transcript-status.json"), QJsonDocument(QJsonObject{
            {"id",cmd.value("id")},{"state","recording"}}).toJson());
    } else {
        put(work.filePath("transcript-status.json"), R"({"state":"recording"})");
    }
    lan_windows_refresh_dock(panel);
    if (recordStart->isEnabled() || !recordStop->isEnabled()) return 37;
    recordStop->click();
    const auto finish=readCommand();
    if (finish.value("action")!="stop") return 38;
    put(work.filePath("transcript-status.json"), QJsonDocument(QJsonObject{
        {"id",finish.value("id")},{"state","idle"},{"detail","saved"}}).toJson());
    lan_windows_refresh_dock(panel);
    if (!recordStart->isEnabled() || recordStop->isEnabled()) return 39;
    QImage bitmap(20,20,QImage::Format_RGB32);
    bitmap.fill(Qt::black);
    if (!bitmap.save(work.filePath("qr.png"))) return 5;
    lan_windows_refresh_dock(panel);
    if (!copy->isEnabled() || link->text().isEmpty() || qr->pixmap().isNull() || !model->text().contains("Base")) return 6;
    const auto buttonColor=[](QWidget *button){return button->grab().toImage().pixelColor(8,5);};
    if (buttonColor(recordStart)!=QColor("#9cf1bf") || buttonColor(recordStop)!=QColor("#a8b0cc") ||
        buttonColor(copy)!=QColor("#f7f8ff")) return 40;
    if (qr->geometry().bottom()>=link->geometry().top()) return 41;
    if (link->text()!="http://fixture.local:8765/?key=0123456789abcdef0123456789abcdef" ||
        fallback->text()!="http://192.168.1.8:8765/?key=0123456789abcdef0123456789abcdef") return 29;
    if (!accel->text().contains("activa") || !engine->accessibleName().startsWith("Argos") ||
        !noise->accessibleName().endsWith("activo")) return 27;
    put(work.filePath("model.json"), R"({"state":"downloading","model":"small","active":"base","backend":"cpu"})");
    put(work.filePath("worker-status.json"), R"({"engine":"whisper","silero":"unavailable"})");
    lan_windows_refresh_dock(panel);
    if (!accel->accessibleName().contains("procesador") || !engine->accessibleName().startsWith("Whisper") ||
        !noise->accessibleName().endsWith("no disponible") || !model->text().contains("Base") ||
        !model->text().contains("Small")) return 28;
    copy->click();
    if (QApplication::clipboard()->text() != link->text()) return 7;
    auto *smart=panel->findChild<QLabel*>("listen-smart-turn");
    auto *bar=panel->findChild<QProgressBar*>("smart-turn-preparing");
    if (!smart || !bar || !bar->isHidden() || !smart->text().contains("desactivado")) return 30;
    put(work.filePath("settings.json"), R"({"experimental_smart_turn":true})");
    put(work.filePath("smart-turn.json"), R"({"state":"loading"})");
    lan_windows_refresh_dock(panel);
    if (bar->isHidden() || bar->minimum()!=0 || bar->maximum()!=0 || !smart->text().startsWith("Preparando")) return 31;
    put(work.filePath("smart-turn.json"), R"({"state":"ready"})");
    lan_windows_refresh_dock(panel);
    if (!bar->isHidden() || !smart->text().contains("CPU")) return 32;
    put(work.filePath("smart-turn.json"), R"({"state":"unavailable"})");
    lan_windows_refresh_dock(panel);
    if (!bar->isHidden() || !smart->text().contains("600 ms")) return 33;
    put(work.filePath("settings.json"), "{}");
    QImage publicBitmap(20,20,QImage::Format_RGB32);
    publicBitmap.fill(Qt::white);
    if (!publicBitmap.save(work.filePath("qr-public.png"))) return 12;
    lan_windows_refresh_dock(panel);
    if (link->text()!="http://fixture.local:8765/" || fallback->text()!="http://192.168.1.8:8765/" || qr->pixmap().isNull() ||
        qr->pixmap().toImage().pixelColor(0,0)!=QColor(Qt::white)) return 13;
    copy->click();
    if (QApplication::clipboard()->text()!="http://fixture.local:8765/") return 14;
    put(work.filePath("settings.json"), R"({"fixed_lan_access":"overlays"})");
    lan_windows_refresh_dock(panel);
    if (!link->text().contains("?key=") || qr->pixmap().isNull() ||
        qr->pixmap().toImage().pixelColor(0,0)!=QColor(Qt::black)) return 15;
    put(work.filePath("settings.json"), "{unreadable");
    lan_windows_refresh_dock(panel);
    if (!link->text().contains("?key=")) return 16;
    bool presentationDone=false;
    if (lan_windows_present_once(panel,true,presentationDone)||presentationDone) return 18;
    main.show();
    dock.hide();
    if (lan_windows_present_once(panel,false,presentationDone)||presentationDone||dock.isVisible()) return 19;
    if (!lan_windows_present_once(panel,true,presentationDone) || !presentationDone) return 20;
    QCoreApplication::processEvents();
    if (!dock.isFloating() || !dock.isVisible() || !dock.isWindow() || dock.widget()!=panel) return 8;
    if (!dock.testAttribute(Qt::WA_ShowWithoutActivating) || dock.size()!=QSize(330,705) ||
        qr->size()!=QSize(216,216) || !dock.windowFlags().testFlag(Qt::WindowStaysOnTopHint) ||
        main.windowFlags().testFlag(Qt::WindowStaysOnTopHint)) return 21;
    pin->setChecked(false);
    if (dock.windowFlags().testFlag(Qt::WindowStaysOnTopHint) || !dock.isVisible()) return 22;
    QWidget *newPanel=lan_windows_make_dock();
    const auto *savedPin=newPanel->findChild<QCheckBox*>("listen-topmost");
    if (!savedPin || savedPin->isChecked()) return 23;
    delete newPanel;
    dock.hide();
    if (lan_windows_present_once(panel,true,presentationDone) || dock.isVisible()) return 24;
    dock.setFloating(false);
    if (dock.isFloating() || main.windowFlags().testFlag(Qt::WindowStaysOnTopHint)) return 25;
    put(work.filePath("radio.json"), R"({"state":"recovering"})");
    lan_windows_refresh_dock(panel);
    if (copy->isEnabled() || !link->text().isEmpty() || !qr->pixmap().isNull()) return 9;
    put(work.filePath("radio.json"), R"({"state":"ready"})");
    put(work.filePath("listen-url"), "file:///private/key");
    lan_windows_refresh_dock(panel);
    if (copy->isEnabled() || !link->text().isEmpty()) return 10;
    main.removeDockWidget(&dock);
    delete panel;
    QCoreApplication::processEvents();
    std::puts("Offscreen dock: reference styling, one-time unfocused float, dismissal, re-dock, pin persistence and access-aware copy/QR verified.");
    return 0;
}
