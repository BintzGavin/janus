import janus.storage.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.math.BigDecimal;

class FrameControls {
 static byte[] bytes(String s){return s.getBytes(StandardCharsets.UTF_8);}
 static void check(boolean x){if(!x)throw new AssertionError();}
 public static void main(String[] argv)throws Exception{
  int[] calls={0};StorageFrame.Owner store=new StorageFrame.Owner(){
   public Map<String,Object> read(){calls[0]++;return Map.of("state",Map.of("revision",10,"text","é😀","number",new BigDecimal("1.25")));}
   public boolean commit(Map<String,Object> prior,Map<String,Object> next){calls[0]++;return false;}
  };
  String read="{\"op\":\"read\",\"args\":[]}\n";
  var got=Json.object(Json.parse(StorageFrame.handle(bytes(read),store)));
  check(Json.object(Json.object(got.get("result")).get("state")).get("revision").equals(BigDecimal.TEN.stripTrailingZeros()));
  String commit="{\"op\":\"commit\",\"args\":[{\"state\":{}},{\"state\":{},\"meta\":{}}]}\n";
  check(new String(StorageFrame.handle(bytes(commit),store),StandardCharsets.UTF_8).equals("{\"result\":false}\n"));
  int before=calls[0];int malformed=0;
  for(String x:List.of("",read.trim(),read+read,read.replace("\n","\r\n"),
    "{\"op\":\"read\",\"op\":\"read\",\"args\":[]}\n",
    "{\"op\":\"read\",\"args\":[],\"extra\":true}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":1,\"\\u0078\":2}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":9007199254740992}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":-0}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":-1e-999}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":1e999}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":\"\\uD800\"}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":\"\\u１２３４\"}},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":{}},{\"state\":{}}]}\n",
    "{\"op\":\"commit\",\"args\":[{\"state\":[]},{\"state\":{},\"meta\":{}}]}\n",
    "{\"op\":\"unknown\",\"args\":[]}\n")){
      try{StorageFrame.handle(bytes(x),store);throw new AssertionError("malformed accepted");}
      catch(IllegalArgumentException|IOException expected){malformed++;}
  }
  for(byte[] bad:new byte[][]{{(byte)0xff,10},new byte[StorageFrame.LIMIT+1]})
    try{StorageFrame.serve(new ByteArrayInputStream(bad),new ByteArrayOutputStream(),store);throw new AssertionError("malformed accepted");}
    catch(IllegalArgumentException|IOException expected){malformed++;}
  check(calls[0]==before);
  var out=new ByteArrayOutputStream();StorageFrame.serve(new ByteArrayInputStream(bytes(read)),out,store);check(out.size()>0);
  try{StorageFrame.serve(new ByteArrayInputStream(bytes(read)),new OutputStream(){ public void write(int x)throws IOException{throw new IOException("broken");}},store);throw new AssertionError();}
  catch(IOException expected){}
  StorageFrame.Owner oversized=new StorageFrame.Owner(){
    public Map<String,Object> read(){return Map.of("state",Map.of("x","x".repeat(StorageFrame.LIMIT)));}
    public boolean commit(Map<String,Object> p,Map<String,Object> n){return true;}
  };
  try{StorageFrame.handle(bytes(read),oversized);throw new AssertionError();}catch(IOException expected){}
  // A Java IdentityHashMap can contain equal string content twice. A nested
  // callback result must not emit ambiguous JSON even when keys differ by identity.
  var duplicate=new IdentityHashMap<String,Object>();duplicate.put(new String("same"),1);duplicate.put(new String("same"),2);
  check(duplicate.size()==2);
  for(Object invalid:List.of(duplicate,Float.valueOf(0.1f),Double.MIN_VALUE)){
    StorageFrame.Owner badOutput=new StorageFrame.Owner(){
      public Map<String,Object> read(){return Map.of("state",Map.of("bad",invalid));}
      public boolean commit(Map<String,Object> p,Map<String,Object> n){return true;}
    };
    var noAck=new ByteArrayOutputStream();
    try{StorageFrame.serve(new ByteArrayInputStream(bytes(read)),noAck,badOutput);throw new AssertionError("ambiguous callback output accepted");}
    catch(IllegalArgumentException expected){check(noAck.size()==0);}
  }
  int callsBefore=calls[0];
  try{StorageFrame.handle(bytes("{\"op\":\"commit\",\"args\":[{\"state\":{\"x\":5e-324}},{\"state\":{},\"meta\":{}}]}\n"),store);throw new AssertionError("subnormal input accepted");}
  catch(IllegalArgumentException expected){check(calls[0]==callsBefore);}
  check(((BigDecimal)Json.parse(Json.encode(Double.valueOf(0.1)))).compareTo(new BigDecimal("0.1"))==0);
  System.out.println("Java callback duplicate decoded keys, Float intent, subnormal input/output: fail closed; normal Double retained PASS");
  System.out.println("Java strict native frame: "+malformed+" malformed refused before callbacks, valid UTF-8/decimal/integer, definite false, oversized output and write failure PASS");
 }
}
