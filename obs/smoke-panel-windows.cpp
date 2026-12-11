#include "panel-windows.h"
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <QApplication>
#include <QClipboard>
#include <QDockWidget>
#include <QFile>
#include <QImage>
#include <QLineEdit>
#include <QMainWindow>
#include <QPushButton>
#include <QLabel>
#include <QPixmap>
#include <QTemporaryDir>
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
    QWidget *panel = lan_windows_make_dock();
    dock.setWidget(panel);
    main.addDockWidget(Qt::RightDockWidgetArea, &dock);
    auto *copy = panel->findChild<QPushButton*>("listen-copy");
    auto *link = panel->findChild<QLineEdit*>("listen-link");
    auto *qr = panel->findChild<QLabel*>("listen-qr");
    auto *model = panel->findChild<QLabel*>("listen-model");
    auto *status = panel->findChild<QLabel*>("listen-status");
    if (!copy || !link || !qr || !model || !status || copy->isEnabled() || !link->text().isEmpty()) return 2;
    lan_windows_refresh_dock(panel);
    if (!status->text().contains("inactiva", Qt::CaseInsensitive)) return 4;
    radio_dir = QDir::toNativeSeparators(work.path()).toStdWString();
    put(work.filePath("model.json"), R"({"state":"ready","active":"base"})");
    put(work.filePath("radio.json"), R"({"state":"ready"})");
    put(work.filePath("listen-url"), "http://192.168.1.8:8765/?key=0123456789abcdef0123456789abcdef\n");
    QImage bitmap(20,20,QImage::Format_RGB32);
    bitmap.fill(Qt::black);
    if (!bitmap.save(work.filePath("qr.png"))) return 5;
    lan_windows_refresh_dock(panel);
    if (!copy->isEnabled() || link->text().isEmpty() || qr->pixmap().isNull() || !model->text().contains("Base")) return 6;
    copy->click();
    if (QApplication::clipboard()->text() != link->text()) return 7;
    put(work.filePath("settings.json"), "{}");
    QImage publicBitmap(20,20,QImage::Format_RGB32);
    publicBitmap.fill(Qt::white);
    if (!publicBitmap.save(work.filePath("qr-public.png"))) return 12;
    lan_windows_refresh_dock(panel);
    if (link->text()!="http://192.168.1.8:8765/" || qr->pixmap().isNull() ||
        qr->pixmap().toImage().pixelColor(0,0)!=QColor(Qt::white)) return 13;
    copy->click();
    if (QApplication::clipboard()->text()!="http://192.168.1.8:8765/") return 14;
    put(work.filePath("settings.json"), R"({"fixed_lan_access":"overlays"})");
    lan_windows_refresh_dock(panel);
    if (!link->text().contains("?key=") || qr->pixmap().isNull() ||
        qr->pixmap().toImage().pixelColor(0,0)!=QColor(Qt::black)) return 15;
    put(work.filePath("settings.json"), "{unreadable");
    lan_windows_refresh_dock(panel);
    if (!link->text().contains("?key=")) return 16;
    main.show();
    dock.setFloating(true);
    dock.show();
    QCoreApplication::processEvents();
    if (!dock.isFloating() || !dock.isVisible() || !dock.isWindow() || dock.widget()!=panel) return 8;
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
    std::puts("Native Qt dock created, detached, refreshed, gated and removed; private copy/QR verified.");
    return 0;
}
