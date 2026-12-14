package com.liveaicapture.mvp.ui.features

/** A rejected request needs changed inputs; uncertain paid outcomes must not be duplicated. */
fun creativeInputMustChange(code:String)=code in setOf("image_request_invalid","image_provider_http",
    "image_authentication","image_configuration","request_invalid","image_outcome_unknown","result_expired","image_output_policy","image_input_policy")
