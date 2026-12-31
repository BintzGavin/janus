#ifndef JANUS_WIRE_H
#define JANUS_WIRE_H
#include <stddef.h>
struct Link;
int wire_dial(const unsigned char *,size_t,struct Link **);
int wire_exchange(struct Link *,const unsigned char *,size_t,unsigned char *,size_t,size_t *);
int wire_next(struct Link *,unsigned char *,size_t,size_t *);
void wire_drop(struct Link *);
#endif
