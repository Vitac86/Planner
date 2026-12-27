// Small GUI host for the embedded x64 CPython DLL. No cmd.exe, PATH lookup,
// shell quoting, temporary unpacking or dependency installation on launch.
#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <wchar.h>

typedef int (__cdecl *PyMain)(int, wchar_t **);
static wchar_t path[32768];

int WINAPI WinMain(HINSTANCE instance, HINSTANCE previous, LPSTR unused, int show) {
    int argc = 0;
    LPWSTR *argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    int check = argv && argc == 2 && !wcscmp(argv[1], L"--self-test");
    DWORD size = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (!size || size >= ARRAYSIZE(path) - 32 || !wcsrchr(path, L'\\'))
        goto missing;

    wcscpy(wcsrchr(path, L'\\'), L"\\lib");
    if (!SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS) ||
        !AddDllDirectory(path))
        goto missing;
    wcscat(path, L"\\python312.dll");
    HMODULE python = LoadLibraryExW(path, NULL,
        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!python) goto missing;
    PyMain run = (PyMain)GetProcAddress(python, "Py_Main");
    if (!run || !argv) goto missing;

    // Only pass our own module and options. Python code is resolved via
    // lib/python312._pth even if another installation is present on the PC.
    wchar_t *args[] = {argv[0], L"-I", L"-B", L"-X", L"utf8", L"-m",
                       L"planner_start", L"--self-test", NULL};
    if (!check) args[7] = NULL;
    int result = run(check ? 8 : 7, args);
    LocalFree(argv);
    if (result && !check)
        MessageBoxW(NULL, L"Не удалось запустить Planner.\n"
            L"Проверьте, что архив распакован полностью и рядом с Planner.exe есть папка lib.\n\n"
            L"Журнал запуска: %LOCALAPPDATA%\\PlannerDesktop\\startup.log",
            L"Planner", MB_OK | MB_ICONERROR);
    return result;
missing:
    if (!check)
        MessageBoxW(NULL, L"Не удалось загрузить компоненты Planner.\n"
            L"Распакуйте ZIP целиком в отдельную папку, например C:\\Planner.\n"
            L"Папка lib должна находиться рядом с Planner.exe.",
            L"Planner", MB_OK | MB_ICONERROR);
    return 2;
}
