#include <winsock2.h>
#include <windows.h>
#include <stdio.h>
#include "windows-pcm-socket.h"

int main(void) {
    WSADATA state;
    if (WSAStartup(MAKEWORD(2, 2), &state)) return 1;
    SOCKET listener = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    SOCKET sender = INVALID_SOCKET, ingress = INVALID_SOCKET;
    int result = 2;
    struct sockaddr_in addr = {0};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    int length = sizeof(addr);
    if (listener == INVALID_SOCKET || bind(listener, (struct sockaddr *)&addr, sizeof(addr)) ||
        listen(listener, 1) || getsockname(listener, (struct sockaddr *)&addr, &length)) goto done;
    sender = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (sender == INVALID_SOCKET || connect(sender, (struct sockaddr *)&addr, sizeof(addr))) goto done;
    ingress = accept(listener, NULL, NULL);
    if (ingress == INVALID_SOCKET) goto done;
    if (pcm_socket_finished(sender)) { result = 3; goto done; }
    if (shutdown(ingress, SD_SEND)) goto done;
    for (int n = 0; n < 100; n++) {
        if (pcm_socket_finished(sender)) { result = 0; break; }
        Sleep(5);
    }
    if (result != 0) fputs("Idle server close must be detected before PCM is dequeued\n", stderr);
    else {
        closesocket(sender);
        closesocket(ingress);
        ingress = INVALID_SOCKET;
        sender = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        result = 4;
        if (sender == INVALID_SOCKET || connect(sender, (struct sockaddr *)&addr, sizeof(addr))) goto done;
        ingress = accept(listener, NULL, NULL);
        if (ingress == INVALID_SOCKET || pcm_socket_finished(sender)) goto done;
        DWORD receive_timeout = 1000;
        if (setsockopt(ingress, SOL_SOCKET, SO_RCVTIMEO, (const char *)&receive_timeout, sizeof(receive_timeout))) goto done;
        const char sample = 42;
        char received = 0;
        if (send(sender, &sample, 1, 0) != 1 ||
            recv(ingress, &received, 1, 0) != 1 || received != sample) goto done;
        result = 0;
        puts("Windows PCM reconnects after idle peer shutdown and delivers the next block.");
    }
done:
    if (ingress != INVALID_SOCKET) closesocket(ingress);
    if (sender != INVALID_SOCKET) closesocket(sender);
    if (listener != INVALID_SOCKET) closesocket(listener);
    WSACleanup();
    return result;
}