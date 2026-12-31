/* Exercise the C ABI against one cooperating, disposable SQLite service. */
#include "janus.h"
#include <stdio.h>
#include <string.h>
#define REQUIRE(test) do { if (!(test)) { fprintf(stderr,"failed line %d\n",__LINE__); return 1; } } while (0)
int main(int argc,char **argv) {
    REQUIRE(argc==3);
    janus_session *s=NULL;
    REQUIRE(janus_open(&s,argv[1],"wrong-owner")==JANUS_INVALID && s==NULL);
    REQUIRE(janus_open(&s,argv[1],argv[2])==JANUS_OK);
    REQUIRE(janus_state(s).code==JANUS_OK);
    janus_reply review=janus_review(s,"[{\"boxes\":6,\"bags\":0},{\"boxes\":4,\"bags\":8},{\"boxes\":0,\"bags\":18}]","meals","max");
    REQUIRE(review.code==JANUS_OK && review.winner==0);
    char id[65]; memcpy(id,review.review,sizeof id);
    REQUIRE(janus_history(s).code==JANUS_OK);
    REQUIRE(janus_inspect(s,id).code==JANUS_OK);
    REQUIRE(janus_recover(s,id,"adopt","missing").code==JANUS_NO_RECEIPT);
    janus_reply adoption=janus_approve(s,id,1,"c-adopt");
    REQUIRE(adoption.code==JANUS_OK);
    char receipt[33]; memcpy(receipt,adoption.receipt,sizeof receipt);
    janus_close(s);s=NULL;
    REQUIRE(janus_open(&s,argv[1],argv[2])==JANUS_OK);
    janus_reply recovered=janus_recover(s,id,"adopt","c-adopt");
    REQUIRE(recovered.code==JANUS_OK && !strcmp(receipt,recovered.receipt));
    printf("%s\n",recovered.text);
    janus_reply undone=janus_undo(s,id,"c-undo","c-adopt");
    REQUIRE(undone.code==JANUS_OK);
    janus_reply inverse=janus_recover(s,id,"undo","c-undo");
    REQUIRE(inverse.code==JANUS_OK && !strcmp(inverse.parent,receipt));
    printf("%s\n",inverse.text);
    printf("%s\n",id);
    janus_close(s);
    return 0;
}
