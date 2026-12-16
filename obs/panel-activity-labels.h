#pragma once
#include <QJsonObject>
#include <QLabel>
#include <QString>

namespace InterpreterStatus {
struct Line {
    QString text;
    QString help;
    const char *color;
};
struct Lines { Line acceleration, translator, noise; };

inline Lines describe(bool ready, const QJsonObject &model, const QJsonObject &worker,
                      const QJsonObject &settings)
{
    const auto dim="#cbd1ed", good="#9cf1bf", wait="#fce08a";
    Line acceleration{QStringLiteral("Aceleración: esperando modelo"),
        QStringLiteral("Indica qué procesador usa el modelo de voz, no si el equipo tiene GPU."), dim};
    const auto backend=model.value("backend").toString();
    if (ready && model.value("state").toString()!="loading" &&
        !model.value("active").toString().isEmpty()) {
        if (backend=="metal" || backend=="cuda") {
            acceleration.text=backend=="cuda" ? QStringLiteral("GPU activa: NVIDIA CUDA")
                                               : QStringLiteral("GPU activa: Metal");
            acceleration.help= backend=="metal" ? QStringLiteral("El modelo de voz usa la GPU mediante Metal.")
                                              : QStringLiteral("El modelo de voz usa la GPU mediante CUDA.");
            acceleration.color=good;
        } else if (backend=="cpu") {
            acceleration.text=QStringLiteral("Usando procesador");
            acceleration.help=QStringLiteral("El modelo de voz usa la CPU de este equipo.");
            acceleration.color=good;
        } else {
            acceleration.text=QStringLiteral("Aceleración: sin confirmar");
        }
    }
    const auto chosen=settings.value("translation_engine").toString();
    const auto engine=ready ? worker.value("engine").toString() : QString();
    Line translator{QStringLiteral("Traductor: esperando voz"),
        QStringLiteral("Muestra qué motor generó una traducción en esta sesión."), wait};
    if (engine=="argos" && chosen=="argos") {
        translator.text=QStringLiteral("Argos traduce el texto reconocido");
        translator.color=good;
    } else if (engine=="whisper") {
        if (chosen=="argos") {
            translator.text=QStringLiteral("Whisper traduce mientras Argos no esté listo");
            translator.color=wait;
        } else {
            translator.text=QStringLiteral("Whisper traduce desde el audio");
            translator.color=good;
        }
    }
    Line noise{QStringLiteral("Silero: sin confirmar"),
        QStringLiteral("Ayuda a detectar habla para no traducir ruido. No cambia el audio original."), dim};
    const auto silero=ready ? worker.value("silero").toString() : QString();
    if (silero=="unavailable")
        noise.text=QStringLiteral("Silero: no disponible");
    else if (silero=="active" && settings.value("experimental_silero").toBool()) {
        noise.text=QStringLiteral("Silero: activo");
        noise.color=good;
    } else if (!settings.value("experimental_silero").toBool())
        noise.text=QStringLiteral("Silero: desactivado");
    else if (ready) {
        noise.text=QStringLiteral("Silero: esperando audio");
        noise.color=wait;
    }
    return {acceleration,translator,noise};
}

inline void apply(QLabel *label, const Line &line)
{
    const bool active=QString::fromLatin1(line.color)==QStringLiteral("#9cf1bf");
    label->setText((active ? QStringLiteral("✓ ") : QStringLiteral("● ")) + line.text);
    label->setAccessibleName(line.text);
    label->setToolTip(line.help);
    label->setStyleSheet(QStringLiteral("color:%1").arg(QString::fromLatin1(line.color)));
}
}
