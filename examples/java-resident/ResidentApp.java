import janus.client.ResidentSession;
import janus.storage.Json;
import java.io.*;
import java.util.*;
import java.nio.*;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.nio.file.attribute.PosixFilePermissions;

/** Disposable synthetic repair-slot application; explicit choice, not policy authority. */
public class ResidentApp {
 static final String ADOPT="java-approve",UNDO="java-reverse";
 static void check(boolean c){if(!c)throw new AssertionError("fixture check failed");}
 static Path intent=Path.of("java-resident-intent.json");
 static void save(String target,String owner,ResidentSession.Review review)throws Exception{
    byte[] b=Json.encode(Map.of("target",target,"owner",owner,"review",review.id(),"evidence",review.raw(),"selected",0,"adopt",ADOPT,"undo",UNDO));
    var attributes=PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------"));
    try(var c=FileChannel.open(intent,Set.of(StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE),attributes)){
       ByteBuffer q=ByteBuffer.wrap(b);while(q.hasRemaining())c.write(q);c.force(true);
    }
    try(var c=FileChannel.open(Path.of("."),StandardOpenOption.READ)){c.force(true);}
 }
 static Map<String,Object> load(String target,String owner)throws Exception{
    var m=Json.object(Json.parse(Files.readAllBytes(intent)));
    check(target.equals(m.get("target"))&&owner.equals(m.get("owner"))&&ADOPT.equals(m.get("adopt"))&&UNDO.equals(m.get("undo"))&&m.get("selected").toString().equals("0"));
    return m;
 }
 public static void main(String[] args)throws Exception{
    if(args.length!=3)System.exit(64);
    String target=args[0],owner=args[1],phase=args[2];
    try(var session=ResidentSession.open(System.in,System.out,target,owner)){
       if(phase.equals("read")){check(!session.state().isEmpty());return;}
       if(phase.equals("plan")||phase.equals("prepare")){
          var initial=session.state();
          ResidentSession.Review review;try{review=session.review(List.of(Map.of("hours",3),Map.of("hours",7),Map.of("hours",13)),"scheduled",ResidentSession.Order.MAX);}catch(IOException e){check(!session.isActive());System.err.println("unconfirmed review");System.exit(7);return;}
          check(review.winner()==1&&review.status().equals("prepared"));
          try{
             check(session.inspect(review.id()).id().equals(review.id())&&session.resume().id().equals(review.id()));
          }catch(IOException e){check(!session.isActive());System.err.println("unconfirmed review");System.exit(7);return;}
          try{review.raw().put("metric","bad");throw new AssertionError();}catch(UnsupportedOperationException expected){}
          try{Json.object(review.quotes().get(0)).put("scheduled",999);throw new AssertionError();}catch(UnsupportedOperationException expected){}
          try{session.approve(review,0,"invalid\0key");throw new AssertionError();}catch(IllegalArgumentException expected){check(session.isActive());}
          save(target,owner,review); // explicit selected index 0; never the implicit winner.
          if(phase.equals("prepare"))return;
          try{
             var adoption=session.approve(review,0,ADOPT);
             check(session.recoverAdoption(review.id(),ADOPT).raw().equals(adoption.raw()));
             check(initial.get("revision").toString().equals("0"));
             System.err.println("review="+review.id()+" adoption="+adoption.id());
          }catch(IOException e){check(!session.isActive());try{session.state();throw new AssertionError();}catch(IllegalStateException closed){}
             System.err.println("unconfirmed; separate original-key recovery");System.exit(7);}
          return;
       }
       var saved=load(target,owner);String id=(String)saved.get("review");
       if(phase.equals("adopt")){
          try{session.approve(session.restoreReview(Json.object(saved.get("evidence"))),0,ADOPT);}
          catch(IOException expected){check(!session.isActive());System.err.println("unconfirmed; separate original-key recovery");System.exit(7);}
          return;
       }
       if(phase.equals("missing")){
          try{session.recoverAdoption(id,"not-dispatched");throw new AssertionError();}
          catch(IOException expected){check(!session.isActive());return;}
       }
       if(phase.equals("replay")){
          try{session.approve(session.restoreReview(Json.object(saved.get("evidence"))),0,ADOPT);throw new AssertionError();}
          catch(IOException expected){check(!session.isActive());return;}
       }
       if(!phase.equals("reverse"))System.exit(64);
       var adoption=session.recoverAdoption(id,ADOPT);
       var reversal=session.undo(id,UNDO,ADOPT,adoption.id());
       check(reversal.parent().equals(adoption.id())&&session.recoverReversal(id,UNDO,adoption.id()).raw().equals(reversal.raw()));
       check(!session.history().isEmpty());
       System.err.println("review="+id+" adoption="+adoption.id()+" reversal="+reversal.id());
    }
 }
}
