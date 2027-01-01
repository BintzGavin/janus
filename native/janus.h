#ifndef JANUS_LOCAL_C_1
#define JANUS_LOCAL_C_1
#ifdef __cplusplus
extern "C" {
#endif
typedef struct janus_session janus_session;
enum janus_code {
  JANUS_OK=0, JANUS_INVALID=1, JANUS_CONNECT=2, JANUS_REMOTE=3,
  JANUS_UNCONFIRMED=4, JANUS_NO_RECEIPT=5, JANUS_CLOSED=6
};
/* No allocation for the caller to free. Text is borrowed until the next call
   or close. OK gives a JSON value, failure gives a diagnostic. IDs are copied.
   winner is zero-based, or -1. Serialize calls and close on the owning thread. */
typedef struct {
  int code, winner;
  char review[65], receipt[33], parent[33];
  const char *text;
} janus_reply;

/* Pass the independently recorded owner, and a socket target descriptor path. */
int janus_open(janus_session **out, const char *target, const char *expected_owner);
/* Supervised resident app only: stdin/stdout are serial protocol pipes. Pass the actual target and pinned owner. */
int janus_open_resident(janus_session **out,const char *absolute_target,const char *expected_owner);
void janus_close(janus_session *);
janus_reply janus_state(janus_session *);
janus_reply janus_history(janus_session *);
janus_reply janus_inspect(janus_session *, const char *review);
janus_reply janus_review(janus_session *, const char *choices_json,
                         const char *metric, const char *order);
janus_reply janus_resume(janus_session *);
janus_reply janus_approve(janus_session *, const char *review, int index,
                          const char *approval_key);
janus_reply janus_undo(janus_session *, const char *review, const char *undo_key,
                       const char *approval_key);
janus_reply janus_recover(janus_session *, const char *review,
                          const char *action, const char *key);
/* Saved Compose decisions: trusted absolute launcher/config and pinned owner.
   Open validates local arguments only; each operation independently checks
   the original owner through the existing saved-decision bridge.
   Calls are serial; reply text is borrowed until next call or close.
   An unconfirmed call closes the logical handle; never redispatch a write. */
typedef struct janus_compose_session janus_compose_session;
int janus_compose_open(janus_compose_session **out,const char *absolute_launcher,
                       const char *absolute_config,const char *expected_owner);
void janus_compose_close(janus_compose_session *);
janus_reply janus_compose_state(janus_compose_session *);
janus_reply janus_compose_inspect(janus_compose_session *,const char *review);
janus_reply janus_compose_evidence(janus_compose_session *,const char *review);
janus_reply janus_compose_approve(janus_compose_session *,const char *review,int index,const char *approval_key);
janus_reply janus_compose_recover(janus_compose_session *,const char *review,const char *action,const char *key);
janus_reply janus_compose_undo(janus_compose_session *,const char *review,const char *undo_key,
                               const char *approval_key,const char *original_receipt);
#ifdef __cplusplus
}
#endif
#endif
