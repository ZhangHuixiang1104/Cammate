package com.liveaicapture.mvp.ui.components

import androidx.navigation.NavHostController

/** Root changes and nested returns have different back-stack semantics. */
object AppRoutes {
    const val HOME="home"
    const val COMMUNITY="community"
    const val CREATION="creation"
    const val SETTINGS="settings"
    const val CAMERA="camera"
    const val COMPOSE="ai_compose"
    const val COCREATE="cocreate"
}

fun NavHostController.openRoot(route: String) {
    navigate(route) { popUpTo(AppRoutes.HOME) { saveState=true }; launchSingleTop=true; restoreState=true }
}

fun NavHostController.returnToOrigin() {
    if(!popBackStack()) navigate(AppRoutes.HOME) { launchSingleTop=true }
}
