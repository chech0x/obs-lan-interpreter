#pragma once
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QElapsedTimer>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QHBoxLayout>
#include <QPushButton>
#include <QSaveFile>
#include <QStandardPaths>
#include <QUuid>
#include <QVBoxLayout>

class TranscriptControls {
    QPushButton *start = nullptr, *stop = nullptr;
    QLabel *label = nullptr;
    QString pending;
    QElapsedTimer confirmation;
    QDir directory;

    void buttons(bool ready, bool recording) {
        start->setEnabled(ready && !recording && pending.isEmpty());
        stop->setEnabled(ready && recording && pending.isEmpty());
    }

    void request(bool recording) {
        const auto documents = QStandardPaths::writableLocation(QStandardPaths::DocumentsLocation);
        if (recording && (documents.isEmpty() || !QDir(documents).exists())) {
            label->setText(QStringLiteral("No se encuentra la carpeta Documentos."));
            return;
        }
        const auto id = QUuid::createUuid().toString(QUuid::Id128);
        QJsonObject command{{"id", id}, {"action", recording ? "start" : "stop"}};
        if (recording) {
            command["documents"] = documents;
            command["stamp"] = QDateTime::currentDateTime().toString("yyyyMMdd-HHmmss-zzz");
        }
        QSaveFile file(directory.filePath("transcript-request.json"));
        const auto bytes = QJsonDocument(command).toJson(QJsonDocument::Compact);
        if (!file.open(QIODevice::WriteOnly) || file.write(bytes) != bytes.size() || !file.commit()) {
            label->setText(QStringLiteral("No se pudo enviar la orden de grabacion."));
            return;
        }
        pending = id;
        confirmation.start();
        buttons(false, false);
        label->setText(recording ? QStringLiteral("Preparando archivos de texto...")
                                 : QStringLiteral("Guardando textos..."));
    }

public:
    void addTo(QVBoxLayout *layout, QWidget *parent) {
        start = new QPushButton(QStringLiteral("Iniciar grabaci\u00f3n de transcripci\u00f3n"), parent);
        stop = new QPushButton(QStringLiteral("Detener grabaci\u00f3n de transcripci\u00f3n"), parent);
        label = new QLabel(parent);
        label->setWordWrap(true);
        label->setTextFormat(Qt::PlainText);
        start->setObjectName("transcript-start");
        stop->setObjectName("transcript-stop");
        label->setObjectName("transcript-status");
        start->setAccessibleName(start->text());
        stop->setAccessibleName(stop->text());
        start->setText(QStringLiteral("Iniciar grabaci\u00f3n"));
        stop->setText(QStringLiteral("Detener grabaci\u00f3n"));
        auto *row = new QHBoxLayout;
        row->addWidget(start, 1);
        row->addWidget(stop, 1);
        layout->addLayout(row);
        layout->addWidget(label);
        buttons(false, false);
        QObject::connect(start, &QPushButton::clicked, parent, [this] { request(true); });
        QObject::connect(stop, &QPushButton::clicked, parent, [this] { request(false); });
    }

    void refresh(const QDir &dir, bool running) {
        directory = dir;
        if (!running) {
            pending.clear();
            buttons(false, false);
            label->setText(QStringLiteral("Grabaci\u00f3n de texto no disponible: activa el filtro."));
            return;
        }
        QFile file(dir.filePath("transcript-status.json"));
        if (!file.open(QIODevice::ReadOnly)) {
            buttons(false, false);
            label->setText(QStringLiteral("Esperando al motor de transcripci\u00f3n."));
            return;
        }
        const auto contents = file.read(4097);
        const auto status = contents.size() <= 4096 ? QJsonDocument::fromJson(contents).object() : QJsonObject();
        if (status.isEmpty())
            return;
        if (!pending.isEmpty() && status.value("id").toString() != pending) {
            if (confirmation.elapsed() < 5000)
                return;
            label->setText(QStringLiteral("El motor no confirma la grabaci\u00f3n. Revisa el filtro."));
            buttons(false, false);
            return;
        }
        pending.clear();
        const auto state = status.value("state").toString();
        const auto detail = status.value("detail").toString();
        buttons(state=="idle" || state=="recording" || state=="error", state=="recording");
        if (state=="recording")
            label->setText(QStringLiteral("Grabando texto: original y traducido."));
        else if (detail=="saved")
            label->setText(QStringLiteral("Textos guardados en Documentos."));
        else if (detail=="interrupted")
            label->setText(QStringLiteral("Grabaci\u00f3n interrumpida. Revisa los textos en Documentos."));
        else if (detail=="overflow" || detail=="write")
            label->setText(QStringLiteral("Se interrumpi\u00f3 la escritura. Los textos pueden estar incompletos."));
        else if (state=="error")
            label->setText(QStringLiteral("No se pudo escribir en Documentos. Revisa los permisos."));
        else
            label->setText(QStringLiteral("Solo texto. Se guarda en Documentos."));
    }
};
