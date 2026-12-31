/* Read-only. Pass a socket target descriptor and the independently saved owner. */
#include "janus.h"
#include <stdio.h>

int main(int argc, char **argv) {
    if (argc != 3) return 64;
    janus_session *s = NULL;
    int code = janus_open(&s, argv[1], argv[2]);
    if (code != JANUS_OK) return code;
    janus_reply history = janus_history(s);
    if (history.code == JANUS_OK) puts(history.text);
    else fprintf(stderr, "%s\n", history.text);
    janus_close(s);
    return history.code;
}
