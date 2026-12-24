cmake_minimum_required(VERSION 3.16)
<<<<<<< HEAD
project(GhostShellGram VERSION 0.5.0 LANGUAGES CXX)
=======
project(GhostShellGram VERSION 0.4.0 LANGUAGES CXX)
>>>>>>> origin/main

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt6 REQUIRED COMPONENTS Widgets)

# Ключи приложения с my.telegram.org (у каждого клиента свои). Подставляются при сборке; можно и позже — файлом api.json рядом с программой.
set(GSG_API_ID "" CACHE STRING "Telegram api_id")
set(GSG_API_HASH "" CACHE STRING "Telegram api_hash")

set(SRC
  src/backend.h src/main.cpp src/theme.cpp src/session.cpp src/models.cpp src/tdbackend.cpp src/mockbackend.cpp
  src/loginwidget.cpp src/mainwindow.cpp src/proxydialog.cpp src/bubbledelegate.cpp
  src/prefs.cpp src/dialogs.cpp src/profile.cpp src/selftest.cpp
  res/resources.qrc)
if(WIN32)
  list(APPEND SRC res/app.rc)
endif()

add_executable(GhostShellGram WIN32 ${SRC})
target_link_libraries(GhostShellGram PRIVATE Qt6::Widgets ${CMAKE_DL_LIBS})
target_compile_definitions(GhostShellGram PRIVATE
  GSG_VERSION="${PROJECT_VERSION}" GSG_API_ID_BUILD="${GSG_API_ID}" GSG_API_HASH_BUILD="${GSG_API_HASH}")
if(MSVC)
  target_compile_options(GhostShellGram PRIVATE /utf-8 /W3)
else()
  target_compile_options(GhostShellGram PRIVATE -Wall -Wextra -Wno-unused-parameter)
endif()
