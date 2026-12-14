package com.liveaicapture.mvp.camera

/** Request history belongs to the current view, not the lifetime of the whole app. */
class GuidanceMemory {
    data class History(val previous: String, val recent: List<String>)
    private var previous = ""
    private val recent = ArrayDeque<String>()

    @Synchronized fun clear() {
        previous = ""
        recent.clear()
    }

    @Synchronized fun snapshot() = History(previous, recent.toList())

    /** Return false for an unchanged sentence, so callers can avoid repeating speech. */
    @Synchronized fun remember(text: String): Boolean {
        val clean = text.trim()
        if (clean.isEmpty()) return false
        val changed = clean != previous
        previous = clean
        recent.remove(clean)
        recent.addLast(clean)
        while (recent.size > 4) recent.removeFirst()
        return changed
    }
}
