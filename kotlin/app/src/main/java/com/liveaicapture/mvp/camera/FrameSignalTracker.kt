package com.liveaicapture.mvp.camera

import kotlin.math.abs

/** Luminance samples are hints, never a semantic scene or blur classifier. */
class FrameSignalTracker {
    data class Signal(val stabilityScore: Float, val stable: Boolean, val viewRevision: Long)

    private var previous: FloatArray? = null
    private var anchor: FloatArray? = null
    private var candidate: FloatArray? = null
    private var candidateSince = 0L
    private var candidateFrames = 0
    private var revision = 0L
    private var filteredScore = .5f
    private var goodFrames = 0
    private var badFrames = 0
    private var stable = false

    fun reset() {
        previous = null
        anchor = null
        clearCandidate()
        revision = 0
        filteredScore = .5f
        goodFrames = 0
        badFrames = 0
        stable = false
    }

    fun observe(sample: FloatArray, nowMs: Long): Signal {
        require(sample.isNotEmpty() && sample.all { it.isFinite() })
        val old = previous
        val score = if (old == null || old.size != sample.size) .5f
            else (1f - distance(old, sample) / .16f).coerceIn(0f, 1f)
        filteredScore = filteredScore * .6f + score * .4f
        previous = sample.copyOf()
        if (filteredScore >= .72f) {
            goodFrames++
            badFrames = 0
            if (goodFrames >= 3) stable = true
        } else if (filteredScore < .45f) {
            badFrames++
            goodFrames = 0
            if (badFrames >= 3) stable = false
        } else {
            goodFrames = 0
            badFrames = 0
        }

        val reference = anchor
        if (reference == null || reference.size != sample.size) {
            anchor = sample.copyOf()
            clearCandidate()
        } else if (distance(reference, sample) < .14f) {
            clearCandidate()
        } else {
            val pending = candidate
            if (pending == null || distance(pending, sample) > .08f) {
                candidate = sample.copyOf()
                candidateSince = nowMs
                candidateFrames = 1
            } else {
                candidateFrames++
                // A passing shake cannot invalidate an in-flight cloud response.
                if (candidateFrames >= 3 && nowMs - candidateSince >= 600) {
                    revision++
                    anchor = sample.copyOf()
                    clearCandidate()
                }
            }
        }
        return Signal(filteredScore, stable, revision)
    }

    private fun clearCandidate() {
        candidate = null
        candidateSince = 0
        candidateFrames = 0
    }

    private fun distance(first: FloatArray, second: FloatArray): Float {
        if (first.size != second.size) return 1f
        // Remove global exposure changes before comparing spatial patterns.
        val delta = second.average().toFloat() - first.average().toFloat()
        return first.indices.sumOf { abs(second[it] - first[it] - delta).toDouble() }
            .toFloat() / first.size
    }
}
