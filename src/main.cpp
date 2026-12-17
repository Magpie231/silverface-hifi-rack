#include "rack.h"

#include <LayerShellQt/Window>
#include <QCommandLineParser>
#include <QDir>
#include <QFileInfo>
#include <QFont>
#include <QGuiApplication>
#include <QImageReader>
#include <QJsonArray>
#include <QJsonDocument>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickImageProvider>
#include <QQuickView>
#include <QSGRendererInterface>
#include <QScreen>
#include <QShortcut>
#include <QStandardPaths>
#include <QTimer>
#include <csignal>

using namespace silver;
namespace {
volatile std::sig_atomic_t interrupted = 0;
void interrupt(int) {
    interrupted = 1;
}
constexpr int width = 1920, height = 1080;

class RackView final : public QQuickView {
  public:
    LayerShellQt::Window *focusOnClick = nullptr;

  protected:
    bool event(QEvent *event) override {
        if (focusOnClick && event->type() == QEvent::MouseButtonPress) {
            focusOnClick->setKeyboardInteractivity(LayerShellQt::Window::KeyboardInteractivityOnDemand);
            focusOnClick = nullptr;
            requestActivate();
        }
        return QQuickView::event(event);
    }
};

QJsonObject load(const QString &file) {
    QFile f(file);
    if (!f.open(QIODevice::ReadOnly))
        qFatal("Unreadable file %s", qPrintable(file));
    QJsonParseError error{};
    auto doc = QJsonDocument::fromJson(f.readAll(), &error);
    if (!doc.isObject())
        qFatal("Invalid %s: %s", qPrintable(file), qPrintable(error.errorString()));
    return doc.object();
}

// QML operates in fixed stage units. Convert the projected coordinates
// once, including the non-square normalization of radii vs vertical offsets.
QJsonValue pixels(const QJsonValue &v) {
    if (v.isArray()) {
        QJsonArray array;
        for (const auto &val : v.toArray())
            array.append(pixels(val));
        return array;
    }
    if (!v.isObject())
        return v;
    auto obj = v.toObject();
    for (auto it = obj.begin(); it != obj.end(); ++it) {
        auto key = it.key();
        if (!it.value().isDouble())
            it.value() = pixels(it.value());
        else if (key == "x" || key == "w" || key == "radius" || key == "core" || key == "full" ||
                 key == "guideRadius" || key == "px")
            it.value() = it.value().toDouble() * width;
        else if (key == "y" || key == "h")
            it.value() = it.value().toDouble() * height;
    }
    return obj;
}

class Plates final : public QQuickImageProvider {
  public:
    Plates(const QString &dir, const QJsonObject &layout)
        : QQuickImageProvider(Image), directory_(dir) {
        auto rects = layout["rects"].toObject();
        const auto items = layout["plates"].toObject();
        for (auto it = items.begin(); it != items.end(); ++it) {
            auto r = rects.value(it.value().toString()).toObject();
            dimensions_[it.key()] = QSize(qRound(r["w"].toDouble()), qRound(r["h"].toDouble()));
        }
        dimensions_["lut_tungsten"] = QSize(256, 1);
    }
    QImage requestImage(const QString &id, QSize *size, const QSize &) override {
        if (!dimensions_.contains(id))
            qFatal("Unknown plate %s", qPrintable(id));
        QImageReader reader(directory_ + "/" + id + ".png");
        QImage im = reader.read();
        if (im.isNull() || im.size() != dimensions_.value(id) ||
            im.text("Silverface-Alpha") != "premultiplied")
            qFatal("Invalid or unregistered associated plate: %s", qPrintable(id));
        im = im.convertToFormat(QImage::Format_RGBA8888);
        if (!im.reinterpretAsFormat(QImage::Format_RGBA8888_Premultiplied))
            qFatal("Could not reinterpret plate %s", qPrintable(id));
        if (size)
            *size = im.size();
        return im;
    }

  private:
    QString directory_;
    QHash<QString, QSize> dimensions_;
};

QString assetsRoot() {
    const auto here = QCoreApplication::applicationDirPath();
    const auto custom = qEnvironmentVariable("SILVERFACE_DATA");
    if (!custom.isEmpty())
        return QDir(custom).absolutePath();
    for (const auto &path : QStringList{here + "/../share/silverface-hifi-rack", here + "/..", here,
                                        QString::fromUtf8(SILVERFACE_SOURCE_DIR)})
        if (QFileInfo::exists(path + "/assets/anchors.json"))
            return QDir(path).absolutePath();
    qFatal("Rack assets are missing. Reinstall or set SILVERFACE_DATA.");
}
int fail(const QString &error) {
    qCritical().noquote() << error;
    return 2;
}
} // namespace

int main(int argc, char **argv) {
    bool windowed = false;
    for (int i = 1; i < argc; i++)
        if (qstrcmp(argv[i], "--windowed") == 0)
            windowed = true;
    if (!windowed)
        qputenv("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell");
    QGuiApplication app(argc, argv);
    app.setApplicationName("silverface-hifi-rack");
    app.setApplicationDisplayName("Silverface Hi-Fi Rack");
    app.setDesktopFileName("io.github.Magpie231.Silverface");
    app.setApplicationVersion("1.0.0");
    // Resolve stage text in design units independent of the desktop's
    // pixel hinting preferences. This applies only to this process.
    auto stageFont = app.font();
    stageFont.setHintingPreference(QFont::PreferNoHinting);
    app.setFont(stageFont);
    QCommandLineParser cli;
    cli.setApplicationDescription("Stereo reel-to-reel console for Audacious and mpv.");
    cli.addHelpOption();
    cli.addVersionOption();
    cli.addOptions(
        {{"output", "Layer-shell target. Defaults to HDMI-A-1.", "name", "HDMI-A-1"},
         {"windowed", "Open a resizable 16:9 preview."},
         {"mpv-socket", "Same-user mpv JSON socket. Use 'off' to disable.", "path"},
         {"mute-foley", "Disable mechanical sound effects."},
         {"hiss", "Enable the very low tape hiss bed while running."},
         {"cue", "Load a frozen CUES record without media or audio.", "name"},
         {"snapshot", "Save the selected cue as a native 1920×1080 PNG, then exit.", "file"},
         {"demo", "Play an animated test score, disconnected from real players."},
         {"fixed-step", "Advance the private demo by one 60 Hz tick per presented frame."},
         {"diagnostics", "Write timing, node and meter JSONL without media names.", "new-file"}});
    cli.process(app);
    Options o;
    o.root = assetsRoot();
    o.output = cli.value("output");
    o.windowed = cli.isSet("windowed");
    o.cue = cli.value("cue");
    o.demo = cli.isSet("demo");
    o.fixedStep = cli.isSet("fixed-step");
    if (o.fixedStep && !o.demo)
        return fail("--fixed-step is only valid with --demo.");
    o.mute = cli.isSet("mute-foley");
    o.hiss = cli.isSet("hiss");
    o.snapshot = cli.value("snapshot");
    o.diagnostics = cli.value("diagnostics");
    o.socket =
        cli.isSet("mpv-socket")
            ? cli.value("mpv-socket")
            : qEnvironmentVariable("SILVERFACE_MPV_SOCKET",
                                   QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation) +
                                       "/mpv.sock");
    if (o.socket == "off")
        o.socket.clear();
    if (o.windowed && cli.isSet("output"))
        return fail("Choose --output or --windowed.");
    if ((!o.snapshot.isEmpty() && (o.cue.isEmpty() || o.windowed)) || (o.demo && !o.cue.isEmpty()))
        return fail("Snapshots require a dedicated output and a single frozen cue.");
    QScreen *target = nullptr;
    if (!o.windowed) {
        if (!app.platformName().startsWith("wayland"))
            return fail("Dedicated mode needs Wayland.");
        if (o.output == "DP-1")
            return fail("DP-1 is reserved for video.");
        for (auto *s : app.screens())
            if (s->name() == o.output)
                target = s;
        if (!target)
            return fail("No matching output " + o.output + ". Refusing to fall back.");
        if (target->size() != QSize(width, height) || !qFuzzyCompare(target->devicePixelRatio(), 1.))
            return fail("Dedicated output must be 1920×1080 at 100% scale.");
    }
    const auto dir = o.root + "/assets";
    const auto manifest = load(dir + "/anchors.json");
    if (manifest["size"].toArray() != QJsonArray{width, height} || manifest["schema"].toInt() != 1 ||
        manifest["alpha"] != "premultiplied")
        return fail("Unsupported asset projection.");
    const auto cues = load(dir + "/cues.json")["CUES"].toObject();
    if (!o.cue.isEmpty() && !cues.contains(o.cue))
        return fail("Unknown cue " + o.cue);
    const auto layout = pixels(manifest).toObject();
    Rack rack(o, manifest, cues);
    RackView view;
    QShortcut closeRack(QKeySequence(Qt::Key_Escape), &view);
    closeRack.setContext(Qt::WindowShortcut);
    closeRack.setAutoRepeat(false);
    QObject::connect(&closeRack, &QShortcut::activated, &view, &QWindow::close);
    view.setResizeMode(QQuickView::SizeRootObjectToView);
    view.setColor(Qt::black);
    view.setTitle(app.applicationDisplayName());
    if (o.windowed) {
        view.setMinimumSize({640, 360});
        view.resize(1280, 720);
    } else {
        view.setFlags(Qt::FramelessWindowHint);
        view.setScreen(target);
        view.resize(width, height);
        using Shell = LayerShellQt::Window;
        auto *layer = Shell::get(&view);
        if (!layer)
            return fail("Layer-shell integration is unavailable.");
        layer->setScreen(target);
        layer->setScope("silverface-hifi-rack");
        layer->setLayer(Shell::LayerTop);
        layer->setAnchors(Shell::Anchors(Shell::AnchorTop) | Shell::AnchorBottom | Shell::AnchorLeft |
                          Shell::AnchorRight);
        layer->setExclusiveZone(-1);
        layer->setDesiredSize(QSize(width, height));
        layer->setActivateOnShow(false);
        // KWin can focus an interactive top layer at map time. Defer enabling
        // input until the first click, which still reaches the rack controls.
        if (qEnvironmentVariable("XDG_CURRENT_DESKTOP").split(':').contains("KDE", Qt::CaseInsensitive)) {
            layer->setKeyboardInteractivity(Shell::KeyboardInteractivityNone);
            view.focusOnClick = layer;
        } else {
            layer->setKeyboardInteractivity(Shell::KeyboardInteractivityOnDemand);
        }
        layer->setCloseOnDismissed(true);
        QObject::connect(&app, &QGuiApplication::screenRemoved, &view, [target, &view](QScreen *s) {
            if (s == target)
                view.close();
        });
        QObject::connect(&view, &QWindow::screenChanged, &view, [target, &view](QScreen *s) {
            if (s != target)
                view.close();
        });
        QObject::connect(target, &QScreen::geometryChanged, &view, [&view](QRect rect) {
            if (rect.size() != QSize(width, height))
                view.close();
        });
    }
    view.engine()->addImageProvider("plate", new Plates(dir, layout));
    view.rootContext()->setContextProperty("geo", layout.toVariantMap());
    view.rootContext()->setContextProperty("deck", &rack);
    view.setSource(QUrl("qrc:/src/Main.qml"));
    if (view.status() != QQuickView::Ready)
        return fail("Stage failed to load.");
    if (!o.diagnostics.isEmpty())
        QObject::connect(&view, &QQuickWindow::frameSwapped, &rack, &Rack::frameSwapped,
                         Qt::DirectConnection);
    view.show();
    QTimer stop;
    std::signal(SIGINT, interrupt);
    std::signal(SIGTERM, interrupt);
    QObject::connect(&stop, &QTimer::timeout, &app, [&] {
        if (interrupted)
            app.quit();
    });
    stop.start(150);
    if (!o.snapshot.isEmpty()) {
        QTimer::singleShot(500, &app, [&] {
            const auto frame = view.grabWindow();
            if (frame.size() != QSize(width, height) ||
                view.rendererInterface()->graphicsApi() == QSGRendererInterface::Software ||
                !frame.save(o.snapshot, "PNG")) {
                qCritical("Failed to capture the hardware-accelerated 1920×1080 stage");
                app.exit(3);
            } else
                app.quit();
        });
    }
    return app.exec();
}
