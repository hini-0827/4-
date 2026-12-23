#include <windows.h>
#include <wchar.h>
int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR args, int n) {
  static wchar_t dir[32768], exe[32768], cmd[32768]; GetModuleFileNameW(NULL, dir, 32768);
  wchar_t *s = wcsrchr(dir, L'\\'); if (s) *s = 0;
  swprintf(exe, 32768, L"%ls\\runtime\\pythonw.exe", dir);
  if (GetFileAttributesW(exe) == INVALID_FILE_ATTRIBUTES) {
    MessageBoxW(NULL, L"압축을 모두 푼 뒤 그 폴더에서 실행해 주세요.", L"4대보험 고지내역 받기", MB_ICONWARNING); return 1; }
  swprintf(cmd, 32768, L"\"%ls\" -I -B \"%ls\\app\\main.py\" %ls", exe, dir, args ? args : L"");
  STARTUPINFOW si; PROCESS_INFORMATION pi; ZeroMemory(&si, sizeof si); si.cb = sizeof si;
  if (!CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
    MessageBoxW(NULL, L"프로그램을 시작하지 못했습니다.", L"4대보험 고지내역 받기", MB_ICONERROR); return 1; }
  return 0; }
