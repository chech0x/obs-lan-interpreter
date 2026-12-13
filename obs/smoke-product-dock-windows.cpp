#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <QApplication>
#include <QCheckBox>
#include <QSettings>
#include <QTemporaryDir>
#include <QDockWidget>
#include <QMainWindow>
#include <QLineEdit>
#include <QPointer>
#include <QPushButton>
#include <cstdio>
#include <cstring>
#ifdef FRONTEND_ADAPTER
namespace { QMainWindow *window; QPointer<QDockWidget> owned; unsigned removed; }
extern "C" __declspec(dllexport) void fixture_main(QMainWindow *w) { window=w; }
extern "C" __declspec(dllexport) unsigned fixture_removed() {return removed;}
extern "C" __declspec(dllexport) void *obs_frontend_get_main_window(){return window;}
extern "C" __declspec(dllexport) bool obs_frontend_add_dock_by_id(const char *id,const char *title,void *view) {
    if (!window || owned || std::strcmp(id,"obs_lan_interpreter_radio")) return false;
    owned=new QDockWidget(QString::fromUtf8(title),window);
    owned->setObjectName(QString::fromUtf8(id));
    owned->setWidget(static_cast<QWidget*>(view));
    window->addDockWidget(Qt::RightDockWidgetArea,owned);
    return true;
}
extern "C" __declspec(dllexport) void obs_frontend_remove_dock(const char *id) {
    if (!owned || std::strcmp(id,"obs_lan_interpreter_radio")) return;
    window->removeDockWidget(owned);
    delete owned.data();
    ++removed;
}
#else
#include <obs.h>
int main(int argc,char **argv) {
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    qInstallMessageHandler([](QtMsgType,const QMessageLogContext &,const QString &s){std::fprintf(stderr,"%s\n",s.toLocal8Bit().constData());});
    if (argc!=4 || qEnvironmentVariable("QT_QPA_PLATFORM")!="minimal") return 1;
    QTemporaryDir preferences;
    if (!preferences.isValid()) return 9;
    QApplication app(argc,argv);
    QSettings::setPath(QSettings::IniFormat,QSettings::UserScope,preferences.path());
    QMainWindow window;
    auto fe=LoadLibraryExW(QString::fromLocal8Bit(argv[1]).toStdWString().c_str(),nullptr,
                           LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!fe) return 2;
    auto mainHook=reinterpret_cast<void(*)(QMainWindow*)>(GetProcAddress(fe,"fixture_main"));
    auto removes=reinterpret_cast<unsigned(*)()>(GetProcAddress(fe,"fixture_removed"));
    if (!mainHook || !removes || !obs_startup("en-US",nullptr,nullptr)) return 3;
    mainHook(&window);
    obs_module_t *module=nullptr;
    if (obs_open_module(&module,argv[2],argv[3]) || !obs_init_module(module)) return 4;
    QPointer<QDockWidget> dock=window.findChild<QDockWidget*>("obs_lan_interpreter_radio");
    if (!dock || !dock->widget()) return 5;
    auto *copy=dock->findChild<QPushButton*>("listen-copy");
    auto *primary=dock->findChild<QLineEdit*>("listen-link");
    auto *fallback=dock->findChild<QLineEdit*>("listen-ip");
    if (!copy || copy->isEnabled() || !primary || !fallback || fallback==primary) return 6;
    if (!fallback->isReadOnly() || fallback->isHidden()) return 14;
    window.show(); dock->setFloating(true); dock->show(); QCoreApplication::processEvents();
    if (!dock->isWindow() || !dock->isVisible() || !dock->isFloating()) return 7;
    auto *pin=dock->findChild<QCheckBox*>("listen-topmost");
    if (!pin) return 10;
    pin->setChecked(true);
    if (!dock->windowFlags().testFlag(Qt::WindowStaysOnTopHint)) return 11;
    pin->setChecked(false);
    if (dock->windowFlags().testFlag(Qt::WindowStaysOnTopHint)) return 12;
    dock->close();
    QCoreApplication::processEvents();
    if (dock->isVisible()) return 13;
    obs_shutdown();
    QCoreApplication::processEvents();
    if (dock || removes()!=1) return 8;
    std::puts("Exact packaged DLL registered, detached, toggled topmost, closed and removed Qt dock via the OBS frontend ABI fixture");
    FreeLibrary(fe);
    return 0;
}
#endif
