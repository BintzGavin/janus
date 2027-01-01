import janus.storage.Json;
import janus.storage.StorageFrame;
import java.nio.file.*;
import java.nio.channels.*;
import java.nio.ByteBuffer;
import java.math.BigDecimal;
import java.util.*;
import java.io.*;

/** Synthetic work-order owner. All participating writers obey its separate lock. */
public class WorkOrders implements StorageFrame.Owner {
    private final Path file,lock;private final String mode;
    WorkOrders(Path file,String mode){this.file=file.toAbsolutePath().normalize();this.lock=this.file.resolveSibling(this.file.getFileName()+".lock");this.mode=mode;}
    interface Action<T>{T run()throws Exception;}
    private <T>T locked(Action<T> action)throws Exception {
        try(FileChannel channel=FileChannel.open(lock,StandardOpenOption.CREATE,StandardOpenOption.WRITE);
            FileLock ignored=channel.lock()){return action.run();}
    }
    private Map<String,Object> load()throws Exception{
        try(InputStream in=Files.newInputStream(file)){
            byte[] b=in.readNBytes(StorageFrame.LIMIT+1);if(b.length>StorageFrame.LIMIT)throw new IOException("oversized work-order state");
            return Json.object(Json.parse(b));
        }
    }
    private void publish(Map<String,Object> next)throws Exception{
        byte[] payload=Json.encode(next);if(payload.length>=StorageFrame.LIMIT-32)throw new IOException("oversized work-order state");
        Path dir=file.getParent(),temp=Files.createTempFile(dir,".janus-write-",".tmp");
        try{
            try(FileChannel ch=FileChannel.open(temp,StandardOpenOption.WRITE,StandardOpenOption.TRUNCATE_EXISTING)){
                ByteBuffer buffer=ByteBuffer.wrap(payload);while(buffer.hasRemaining())ch.write(buffer);ch.force(true);
            }
            // No fallback to a non-atomic rename. File content includes state
            // and Janus metadata, so they are one generation.
            Files.move(temp,file,StandardCopyOption.ATOMIC_MOVE,StandardCopyOption.REPLACE_EXISTING);
            try(FileChannel ch=FileChannel.open(dir,StandardOpenOption.READ)){ch.force(true);}
        }finally{Files.deleteIfExists(temp);}
    }
    private static long integer(Object x){
        if(!(x instanceof BigDecimal n))throw new IllegalArgumentException("expected integer");return n.longValueExact();
    }
    private static List<?> rows(Map<String,Object> state){
        if(!state.keySet().equals(Set.of("revision","orders"))||!(state.get("orders") instanceof List<?> a))throw new IllegalArgumentException("invalid work-order state");return a;
    }
    private static void shape(Map<String,Object> old,Map<String,Object> next){
        List<?> a=rows(old),b=rows(next);
        if(a.size()!=b.size())throw new IllegalArgumentException("work orders must retain membership");
        if(old.equals(next))return;
        if(integer(next.get("revision"))!=integer(old.get("revision"))+1)throw new IllegalArgumentException("expected next revision");
        for(int i=0;i<a.size();i++){
            var x=Json.object(a.get(i));var y=Json.object(b.get(i));
            if(!y.keySet().equals(Set.of("id","hours","priority","assigned"))||
                !Objects.equals(x.get("id"),y.get("id"))||!Objects.equals(x.get("hours"),y.get("hours"))||
                !Objects.equals(x.get("priority"),y.get("priority"))||!(y.get("assigned") instanceof Boolean))
                throw new IllegalArgumentException("only order assignment can change");
        }
    }
    @Override public Map<String,Object> read()throws Exception{return locked(this::load);}
    @Override public boolean commit(Map<String,Object> prior,Map<String,Object> next)throws Exception{
        return locked(()->{
            Map<String,Object> now=load();if(!now.equals(prior))return false;
            if(!next.keySet().equals(Set.of("state","meta")))throw new IllegalArgumentException("unknown work-order snapshot field");
            var oldState=Json.object(now.get("state"));var newState=Json.object(next.get("state"));
            shape(oldState,newState);
            boolean changed=!oldState.equals(newState);
            publish(next);
            if(changed&&mode.equals("after"))Runtime.getRuntime().halt(91); // real committed result, no ACK
            return true;
        });
    }
    void init()throws Exception{
        locked(()->{if(Files.exists(file))throw new IOException("already initialized");
            publish(Json.object(Json.parse("{\"state\":{\"revision\":0,\"orders\":[{\"id\":\"inspection-α\",\"hours\":4,\"priority\":8,\"assigned\":false},{\"id\":\"repair-B\",\"hours\":2,\"priority\":3,\"assigned\":false}]}}".getBytes(java.nio.charset.StandardCharsets.UTF_8))));return null;});
    }
    void edit()throws Exception{
        locked(()->{var next=load();var state=Json.object(next.get("state"));var row=Json.object(rows(state).get(0));
            row.put("hours",BigDecimal.valueOf(integer(row.get("hours"))+1));publish(next);return null;});
    }
    public static void main(String[] args){
        try{
            if(args.length!=2)throw new IllegalArgumentException("expected file and mode");
            WorkOrders app=new WorkOrders(Path.of(args[0]),args[1]);
            switch(args[1]){
                case "init" -> app.init();case "edit" -> app.edit();
                case "normal","after" -> StorageFrame.serve(System.in,System.out,app);
                default -> throw new IllegalArgumentException("invalid mode");
            }
        }catch(Exception e){System.err.println("work-order operation refused");System.exit(1);}
    }
}
