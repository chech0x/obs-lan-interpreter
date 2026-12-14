#include <QApplication>
#include "panel-activity-labels.h"
#include <QCheckBox>
#include <QEventLoop>
#include <QLabel>
#include <QTimer>
#include <dlfcn.h>
#include <QDockWidget>
#include <QMainWindow>
#include <QPointer>
#include <QPushButton>
#include <QProgressBar>
#include <cstdio>
#include <cstring>
namespace { QMainWindow *window; QPointer<QDockWidget> owned; unsigned removed; }
extern "C" void *obs_frontend_get_main_window(){return window;}
extern "C" bool obs_frontend_add_dock_by_id(const char *id,const char *title,void *view) {
    if (!window || owned || std::strcmp(id,"obs_lan_interpreter_radio")) return false;
    owned=new QDockWidget(QString::fromUtf8(title),window);
    owned->setObjectName(QString::fromUtf8(id));
    owned->setWidget(static_cast<QWidget*>(view));
    window->addDockWidget(Qt::RightDockWidgetArea,owned);
    owned->hide();
    return true;
}
extern "C" void obs_frontend_remove_dock(const char *id) {
    if (!owned || std::strcmp(id,"obs_lan_interpreter_radio")) return;
    window->removeDockWidget(owned);
    delete owned.data();
    ++removed;
}
#include <obs.h>
int main(int argc,char **argv) {
    qInstallMessageHandler([](QtMsgType,const QMessageLogContext &,const QString &s){
        std::fprintf(stderr,"%s\n",s.toLocal8Bit().constData());
    });
    if (argc!=3 || qEnvironmentVariable("QT_QPA_PLATFORM")!="minimal") return 1;
    QApplication app(argc,argv);
    QMainWindow testWindow;
    if (!obs_startup("en-US",nullptr,nullptr)) return 3;
    window=&testWindow;
    obs_module_t *module=nullptr;
    if (obs_open_module(&module,argv[1],argv[2]) || !obs_init_module(module)) return 4;
    QPointer<QDockWidget> dock=window->findChild<QDockWidget*>("obs_lan_interpreter_radio");
    if (!dock || !dock->widget()) return 5;
    for (const char* id : {"listen-acceleration","listen-translator","listen-silero"}) {
        auto *label = dock->findChild<QLabel*>(id);
        if (!label || label->accessibleName().isEmpty() || label->toolTip().isEmpty()) return 15;
    }
    const auto waiting=InterpreterStatus::describe(false,{}, {}, {});
    if (waiting.acceleration.text.contains("activa") || !waiting.noise.text.contains("desactivado")) return 16;
    const auto active=InterpreterStatus::describe(true,{{"backend","metal"},{"active","base"}},{{"engine","argos"},{"silero","active"}},{{"translation_engine","argos"},{"experimental_silero",true}});
    if (!active.acceleration.text.contains("activa") || !active.translator.text.startsWith("Argos") ||
        !active.noise.text.endsWith("activo")) return 17;
    const auto fallback=InterpreterStatus::describe(true,{{"backend","cpu"},{"active","base"}},{{"engine","whisper"},{"silero","unavailable"}},{{"translation_engine","argos"}});
    if (!fallback.acceleration.text.contains("procesador") || !fallback.translator.text.startsWith("Whisper") ||
        !fallback.noise.text.endsWith("no disponible")) return 18;
    const auto cuda=InterpreterStatus::describe(true,{{"backend","cuda"},{"active","base"}},{},{});
    if (!cuda.acceleration.help.contains("CUDA")) return 19;
    auto *copy=dock->findChild<QPushButton*>("listen-copy");
    auto *ip=dock->findChild<QPushButton*>("listen-copy-ip");
    auto *progress=dock->findChild<QProgressBar*>("argos-download-progress");
    if (!copy || copy->isEnabled() || !ip || ip->isEnabled() ||
        !progress || !progress->isHidden()) return 6;
    auto *start=dock->findChild<QPushButton*>("transcript-start");
    auto *stop=dock->findChild<QPushButton*>("transcript-stop");
    if (!start || !stop || start->isEnabled() || stop->isEnabled()) return 20;
    auto *pin=dock->findChild<QCheckBox*>("listen-topmost");
    auto *qr=dock->findChild<QLabel*>("listen-qr");
    if (!pin || !qr || qr->size()!=QSize(270,270)) return 9;
    auto step=[]{
        QEventLoop loop;
        QTimer::singleShot(300,&loop,&QEventLoop::quit);
        loop.exec();
    };
    auto lib=dlopen(argv[1],RTLD_NOLOAD|RTLD_LAZY);
    auto request=lib ? reinterpret_cast<void (*)()>(dlsym(lib,"lan_macos_panel_request_open")) : nullptr;
    if (!request) return 10;
    request();
    step(); // An activation may arrive before the frontend becomes visible.
    if (dock->isVisible() || dock->isFloating()) return 11;
    window->show();
    step();
    if (!dock->isWindow() || !dock->isVisible() || !dock->isFloating()) return 7;
    pin->setChecked(true);
    if (!dock->windowFlags().testFlag(Qt::WindowStaysOnTopHint)) return 12;
    pin->setChecked(false);
    if (dock->windowFlags().testFlag(Qt::WindowStaysOnTopHint)) return 13;
    dock->close();
    request();
    step();
    if (dock->isVisible()) return 14; // Do not reopen a user-dismissed dock.
    dlclose(lib);
    obs_shutdown();
    QCoreApplication::processEvents();
    if (dock || removed!=1) return 8;
    std::puts("Extracted macOS module registered, auto-floated once and removed its Qt dock with libOBS via the frontend ABI fixture");
    return 0;
}
