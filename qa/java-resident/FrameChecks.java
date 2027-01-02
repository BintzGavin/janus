import janus.client.ResidentSession;
import java.io.*;
import java.util.*;
import java.nio.charset.StandardCharsets;
class FrameChecks{
 static byte[] b(String s){return s.getBytes(StandardCharsets.UTF_8);}
 static void assertTrue(boolean x){if(!x)throw new AssertionError();}
 static ResidentSession open(String reply,ByteArrayOutputStream out)throws IOException{return ResidentSession.open(new ByteArrayInputStream(b("{\"ready\":true}\n"+reply)),out,"/trusted","original");}
 public static void main(String[] args)throws Exception{
   for(String bad:List.of("{\"result\":{},\"result\":{}}\n","{\"result\":{},\"error\":\"bad\"}\n","{\"error\":\"refused\"}\n","{\"result\":[] }\n","{\"result\":{\"duplicate\":1,\"duplicate\":2}}\n","{\"result\":{}}\r\n","{\"result\":{}}","x".repeat(1024*1024)+"\n")){
    var sent=new ByteArrayOutputStream();var s=open(bad,sent);
    try{s.state();throw new AssertionError("malformed reply accepted");}catch(IOException expected){assertTrue(!s.isActive());}
    int size=sent.size();try{s.state();throw new AssertionError();}catch(IllegalStateException expected){assertTrue(sent.size()==size);}
   }
   var sent=new ByteArrayOutputStream();var s=open("{\"result\":{\"revision\":0}}\n",sent);
   try{s.inspect("not-a-review");throw new AssertionError();}catch(IllegalArgumentException expected){assertTrue(s.isActive()&&sent.size()==0);}
   assertTrue(s.state().containsKey("revision")&&s.isActive());s.close();
   try{ResidentSession.open(new ByteArrayInputStream(b("{\"ready\":false}\n")),sent,"/trusted","original");throw new AssertionError();}catch(IOException expected){}
   System.out.println("Java resident native frame: 8 malformed/refused/oversized replies retire session, no subsequent writes, invalid predispatch retains session, exact greeting PASS");
 }
}
