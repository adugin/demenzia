pragma Singleton
import QtQuick

QtObject {
    signal push(string page)
    signal pop()
    signal home()
    signal exitRequested()
    signal tab(int index)
    signal sheet(string kind)
    signal message(string text, bool error)
    signal ask(string title, string detail, string action, var options)
}
