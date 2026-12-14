package com.liveaicapture.mvp.ui.features

import com.liveaicapture.mvp.data.CommunityUiState

/** Only editable inputs are scoped; durable job IDs and progress are never reset here. */
internal class CreationDraftStore {
    private data class Draft(val post:Int?=null,val image:String?=null,val prompt:String="",val strength:Float=.5f)
    private val values=mutableMapOf<String,Draft>()
    private var active="compose"
    fun remember(state: CommunityUiState) {
        values[active]=Draft(state.referencePostId,state.referenceImageUri,state.composeCreativePrompt,state.composeStrength)
    }
    fun enter(mode:String,state:CommunityUiState):CommunityUiState {
        require(mode in setOf("compose","cocreate"))
        active=mode
        val draft=values[mode]?:Draft()
        return state.copy(referencePostId=draft.post,referenceImageUri=draft.image,
            composeCreativePrompt=draft.prompt,composeStrength=draft.strength,
            remakeGuide=null,remakeAnalysis=null,errorMessage=null)
    }
    fun clear(){values.clear();active="compose"}
}
