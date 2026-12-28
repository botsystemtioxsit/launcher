cmake_minimum_required(VERSION 3.16)
project(GhostShellGram VERSION 0.11.4 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 REQUIRED COMPONENTS Widgets)
if(NOT ANDROID)
  find_package(Qt6 REQUIRED COMPONENTS Network)   # один Gram на профиль (singleinstance.cpp)
endif()

# Список чатов телефона на видеокарте (Qt Quick). На Android включён всегда; на компьютере — только для проверки (-DGSG_QUICK_LIST=ON).
option(GSG_QUICK_LIST "Список чатов телефона на Qt Quick" ${ANDROID})
if(GSG_QUICK_LIST)
  find_package(Qt6 REQUIRED COMPONENTS Quick QuickWidgets Qml)
endif()

# Ключи приложения с my.telegram.org (у каждого клиента свои). Подставляются при сборке; можно и позже — файлом api.json рядом с программой.
set(GSG_API_ID "" CACHE STRING "Telegram api_id")
set(GSG_API_HASH "" CACHE STRING "Telegram api_hash")
set(GSG_ANDROID_VERSION_CODE 1 CACHE STRING "Номер сборки для Android (растёт с каждой версией)")

set(SRC
  src/backend.h src/main.cpp src/theme.cpp src/session.cpp src/models.cpp src/tdbackend.cpp src/mockbackend.cpp
  src/loginwidget.cpp src/mainwindow.cpp src/proxydialog.cpp src/bubbledelegate.cpp
  src/mobile.cpp src/prefs.cpp src/tabs.cpp src/dialogs.cpp src/profile.cpp src/profilepanel.cpp src/emoji.cpp src/stories.cpp src/kinetic.cpp src/phonelist.cpp src/sheet.cpp src/selftest.cpp src/singleinstance.cpp src/notifyhub.cpp
  res/resources.qrc)
if(WIN32)
  list(APPEND SRC res/app.rc)
endif()
if(GSG_QUICK_LIST)
  list(APPEND SRC src/quicklist.cpp src/quicklist.h qml/qml.qrc)
endif()

if(ANDROID)
  # Телефон: Qt собирает программу как библиотеку, а APK делает цель «apk» (androiddeployqt).
  qt_add_executable(GhostShellGram ${SRC})
  # Библиотека Telegram (libtdjson.so для Android) кладётся в APK рядом с программой.
  set(GSG_TDJSON "" CACHE FILEPATH "Путь к libtdjson.so для Android (arm64-v8a)")
  set_target_properties(GhostShellGram PROPERTIES
    QT_ANDROID_PACKAGE_SOURCE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/android
    QT_ANDROID_VERSION_NAME ${PROJECT_VERSION}
    QT_ANDROID_VERSION_CODE ${GSG_ANDROID_VERSION_CODE}
    QT_ANDROID_MIN_SDK_VERSION 24
    QT_ANDROID_TARGET_SDK_VERSION 34)
  if(GSG_TDJSON)
    set_property(TARGET GhostShellGram APPEND PROPERTY QT_ANDROID_EXTRA_LIBS ${GSG_TDJSON})
  endif()
else()
  add_executable(GhostShellGram WIN32 ${SRC})
endif()
target_link_libraries(GhostShellGram PRIVATE Qt6::Widgets ${CMAKE_DL_LIBS})
if(NOT ANDROID)
  target_link_libraries(GhostShellGram PRIVATE Qt6::Network)
endif()
if(GSG_QUICK_LIST)
  target_link_libraries(GhostShellGram PRIVATE Qt6::Quick Qt6::QuickWidgets Qt6::Qml)
  target_compile_definitions(GhostShellGram PRIVATE GSG_QUICK_LIST=1)
  if(ANDROID)   # androiddeployqt по этой папке находит, какие модули QML (QtQuick) положить в APK
    set_property(TARGET GhostShellGram PROPERTY QT_QML_ROOT_PATH ${CMAKE_CURRENT_SOURCE_DIR}/qml)
  endif()
endif()
target_compile_definitions(GhostShellGram PRIVATE
  GSG_VERSION="${PROJECT_VERSION}" GSG_API_ID_BUILD="${GSG_API_ID}" GSG_API_HASH_BUILD="${GSG_API_HASH}")
if(MSVC)
  target_compile_options(GhostShellGram PRIVATE /utf-8 /W3)
else()
  target_compile_options(GhostShellGram PRIVATE -Wall -Wextra -Wno-unused-parameter)
endif()
