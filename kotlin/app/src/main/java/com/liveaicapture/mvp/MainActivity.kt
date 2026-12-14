package com.liveaicapture.mvp

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.foundation.layout.padding
import com.liveaicapture.mvp.ui.components.RootNavigation
import com.liveaicapture.mvp.ui.components.LocalRootNavigationProvided
import com.liveaicapture.mvp.ui.CreationScreen
import com.liveaicapture.mvp.ui.CocreateScreen
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.liveaicapture.mvp.ui.CameraScreen
import com.liveaicapture.mvp.ui.CommunityPostDetailScreen
import com.liveaicapture.mvp.ui.CommunityPublishScreen
import com.liveaicapture.mvp.ui.CommunityScreen
import com.liveaicapture.mvp.ui.CommunityToolsScreen
import com.liveaicapture.mvp.ui.EditProfileScreen
import com.liveaicapture.mvp.ui.FeedbackScreen
import com.liveaicapture.mvp.ui.AgentScreen
import com.liveaicapture.mvp.ui.HomeScreen
import com.liveaicapture.mvp.ui.AiComposeScreen
import com.liveaicapture.mvp.ui.LoginScreen
import com.liveaicapture.mvp.ui.LikedPostsScreen
import com.liveaicapture.mvp.ui.MainViewModel
import com.liveaicapture.mvp.ui.PoseRecommendScreen
import com.liveaicapture.mvp.ui.PoseReferenceDetailScreen
import com.liveaicapture.mvp.ui.RegisterScreen
import com.liveaicapture.mvp.ui.RetouchScreen
import com.liveaicapture.mvp.ui.SettingsScreen
import com.liveaicapture.mvp.ui.theme.CamMateTheme
import com.liveaicapture.mvp.ui.components.openRoot
import com.liveaicapture.mvp.ui.components.returnToOrigin
import androidx.lifecycle.compose.collectAsStateWithLifecycle

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CamMateTheme {
                CamMateApp()
            }
        }
    }
}

@Composable
fun CamMateApp() {
    val navController = rememberNavController()
    val vm: MainViewModel = viewModel()
    val authState by vm.authUiState.collectAsStateWithLifecycle()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentRoute = backStackEntry?.destination?.route
    val openHome: () -> Unit = { navController.openRoot("home") }
    val openCamera: () -> Unit = {
        navController.navigate("camera") {
            launchSingleTop = true
        }
    }
    val openCommunity: () -> Unit = { navController.openRoot("community") }
    val openSettings: () -> Unit = { navController.openRoot("settings") }
    val openAiComposeWithPost: (Int) -> Unit = { postId ->
        vm.enterCreationDraft("compose")
        vm.selectCommunityReferencePost(postId)
        vm.useLatestPhotoForCreation()
        navController.navigate("ai_compose") {
            launchSingleTop = true
        }
    }
    val openPoseRecommendWithPost: (Int) -> Unit = { postId ->
        vm.selectPoseReferencePost(postId)
        vm.requestRemakeGuide(postId)
        navController.navigate("pose_recommend_detail/$postId") {
            launchSingleTop = true
        }
    }

    LaunchedEffect(authState.checkingSession, authState.authenticated, currentRoute) {
        if (authState.checkingSession) return@LaunchedEffect
        val route = currentRoute ?: return@LaunchedEffect

        if (route == "splash") {
            val target = if (authState.authenticated) "home" else "login"
            navController.navigate(target) {
                popUpTo("splash") { inclusive = true }
                launchSingleTop = true
            }
            return@LaunchedEffect
        }

        val authPages = setOf("login", "register")
        if (authState.authenticated && route in authPages) {
            navController.navigate("home") {
                popUpTo(navController.graph.id) { inclusive = true }
                launchSingleTop = true
            }
            return@LaunchedEffect
        }

        if (!authState.authenticated && route !in authPages) {
            navController.navigate("login") {
                popUpTo(navController.graph.id) { inclusive = true }
                launchSingleTop = true
            }
        }
    }

    Scaffold(containerColor = if (currentRoute == "camera") androidx.compose.ui.graphics.Color(0xFF151714) else androidx.compose.material3.MaterialTheme.colorScheme.background, bottomBar = {
        if (currentRoute in setOf("home", "community", "creation", "settings")) {
            RootNavigation(currentRoute) { target ->
                navController.openRoot(target)
            }
        }
    }) { rootPadding ->
      CompositionLocalProvider(LocalRootNavigationProvided provides true) {
    NavHost(
        modifier = Modifier.padding(rootPadding).consumeWindowInsets(rootPadding),
        navController = navController,
        startDestination = "splash",
    ) {
        composable("splash") {
            SplashScreen()
        }
        composable("login") {
            LoginScreen(
                viewModel = vm,
                openRegister = { navController.navigate("register") },
            )
        }
        composable("register") {
            RegisterScreen(
                viewModel = vm,
                onBackToLogin = { navController.popBackStack() },
            )
        }
        composable("home") {
            HomeScreen(
                viewModel = vm,
                openCamera = openCamera,
                openRetouch = { navController.navigate("retouch") },
                openPoseRecommend = { navController.navigate("reference_library") },
                openAiCompose = { navController.navigate("ai_compose") },
                openAgent = { navController.navigate("agent") },
                openCommunity = openCommunity,
                openSettings = openSettings,
                openPost = { navController.navigate("community_post/$it") },
            )
        }
        composable("creation") {
            CreationScreen(
                main = vm,
                openAgent = { navController.navigate("agent") },
                openCompose = { vm.enterCreationDraft("compose"); vm.useLatestPhotoForCreation(); navController.navigate("ai_compose") },
                openCocreate = { vm.enterCreationDraft("cocreate"); navController.navigate("cocreate") },
                openHistory = { navController.navigate("creation_history") },
                openRetouch = { navController.navigate("retouch") },
            )
        }
        composable("cocreate") {
            CocreateScreen(vm, onBack = { navController.popBackStack() },
                pickReference = { navController.navigate("community_picker") })
        }
        composable("creation_history") {
            com.liveaicapture.mvp.ui.CreationHistoryScreen(vm, onBack = { navController.popBackStack() })
        }
        composable("reference_library") {
            AgentScreen(vm,onBack={navController.returnToOrigin()},section="references",
                openCamera={navController.navigate("camera")},openCompose={navController.navigate("ai_compose")},
                openReferenceChat={navController.navigate("agent_reference/$it")})
        }
        composable("agent_reference/{referenceId}",arguments=listOf(navArgument("referenceId"){type=NavType.IntType})) { entry ->
            AgentScreen(vm,onBack={navController.returnToOrigin()},referenceId=entry.arguments?.getInt("referenceId"),
                openCamera={navController.navigate("camera")},openCompose={navController.navigate("ai_compose")})
        }
        composable("agent") {
            AgentScreen(vm, onBack = { navController.popBackStack() }, openCamera = { navController.navigate("camera") },
                openCompose = { vm.enterCreationDraft("compose"); vm.useLatestPhotoForCreation(); navController.navigate("ai_compose") },
                openCocreate = { vm.enterCreationDraft("cocreate"); navController.navigate("cocreate") })
        }
        composable("camera") {
            CameraScreen(
                viewModel = vm,
                backToCapture = { navController.returnToOrigin() },
                openRetouch = {
                    navController.navigate("retouch") {
                        popUpTo("camera") { inclusive = false }
                        launchSingleTop = true
                    }
                },
                openFeedback = { navController.navigate("feedback") },
            )
        }
        composable("pose_recommend") {
            PoseRecommendScreen(
                viewModel = vm,
                onBackToCapture = { navController.returnToOrigin() },
                openPostDetail = { postId -> navController.navigate("pose_recommend_detail/$postId") },
                openLibrary = { navController.navigate("reference_library") },
            )
        }
        composable(
            route = "pose_recommend_detail/{postId}",
            arguments = listOf(navArgument("postId") { type = NavType.IntType }),
        ) { entry ->
            val postId = entry.arguments?.getInt("postId") ?: 0
            PoseReferenceDetailScreen(
                viewModel = vm,
                postId = postId,
                onBack = { navController.popBackStack() },
            )
        }
        composable("ai_compose") {
            AiComposeScreen(
                viewModel = vm,
                onBackToCapture = { navController.returnToOrigin() },
                onOpenCommunityPicker = { navController.navigate("community_picker") },
            )
        }
        composable("community_picker") {
            CommunityScreen(
                viewModel = vm,
                openCapture = { navController.popBackStack() },
                openCamera = openCamera,
                openSettings = openSettings,
                openPublish = {},
                openPostDetail = { _ -> },
                openAiComposeWithPost = { _ -> },
                openPoseRecommendWithPost = { _ -> },
                pickerMode = true,
                onPickReference = { postId ->
                    vm.selectCommunityReferencePost(postId)
                    navController.popBackStack()
                },
            )
        }
        composable("settings") {
            SettingsScreen(
                viewModel = vm,
                openHome = openHome,
                openCommunity = openCommunity,
                openCamera = openCamera,
                openPublish = { navController.navigate("community_publish") },
                openEditProfile = { navController.navigate("edit_profile") },
                openLikedPosts = { navController.navigate("liked_posts") },
                openPostDetail = { postId -> navController.navigate("community_post/$postId") },
            )
        }
        composable("edit_profile") {
            EditProfileScreen(
                viewModel = vm,
                onBack = { navController.popBackStack() },
                openCamera = openCamera,
            )
        }
        composable("liked_posts") {
            LikedPostsScreen(
                viewModel = vm,
                onBack = { navController.popBackStack() },
                openPostDetail = { postId -> navController.navigate("community_post/$postId") },
            )
        }
        composable("retouch") {
            RetouchScreen(
                viewModel = vm,
                onBackToCamera = { navController.returnToOrigin() },
                openFeedback = { navController.navigate("feedback") },
            )
        }
        composable("feedback") {
            FeedbackScreen(
                viewModel = vm,
                finishToCamera = {
                    vm.dismissFeedbackScreen()
                    if(!navController.popBackStack("retouch",true)) navController.returnToOrigin()
                },
                onBack = {
                    vm.dismissFeedbackScreen()
                    navController.returnToOrigin()
                },
            )
        }
        composable("community") {
            CommunityScreen(
                viewModel = vm,
                openCapture = openHome,
                openCamera = openCamera,
                openSettings = openSettings,
                openPublish = { navController.navigate("community_publish") },
                openPostDetail = { postId -> navController.navigate("community_post/$postId") },
                openAiComposeWithPost = openAiComposeWithPost,
                openPoseRecommendWithPost = openPoseRecommendWithPost,
            )
        }
        composable(
            route = "community_post/{postId}",
            arguments = listOf(navArgument("postId") { type = NavType.IntType }),
        ) { entry ->
            val postId = entry.arguments?.getInt("postId") ?: 0
            CommunityPostDetailScreen(
                viewModel = vm,
                postId = postId,
                onBackToCommunity = { navController.popBackStack() },
                openAiComposeWithPost = openAiComposeWithPost,
                openPoseRecommendWithPost = openPoseRecommendWithPost,
            )
        }
        composable("community_publish") {
            CommunityPublishScreen(
                viewModel = vm,
                onBackToCommunity = {
                    if (!navController.popBackStack()) {
                        openCommunity()
                    }
                },
                onPublishedToCommunityHome = { navController.openRoot("community") },
            )
        }
        composable("community_tools") {
            CommunityToolsScreen(
                viewModel = vm,
                onBackToCommunity = {
                    if (!navController.popBackStack()) {
                        openCommunity()
                    }
                },
            )
        }
    }
      }
    }
}

@Composable
fun SplashScreen() {
    Surface(
        modifier = Modifier.fillMaxSize(),
        color = MaterialTheme.colorScheme.background,
    ) {
        Box(
            modifier = Modifier.fillMaxSize(),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = "CamMate",
                style = MaterialTheme.typography.headlineLarge,
                color = MaterialTheme.colorScheme.primary,
            )
        }
    }
}
