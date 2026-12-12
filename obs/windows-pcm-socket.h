#pragma once
/* PCM ingress never sends a response. Readable means EOF or an invalid stream;
 * either way, do not enqueue a block on that socket. */
static int pcm_socket_finished(SOCKET s) {
    fd_set read_ready;
    FD_ZERO(&read_ready);
    FD_SET(s, &read_ready);
    struct timeval wait = {0, 0};
    return select(0, &read_ready, NULL, NULL, &wait) != 0;
}