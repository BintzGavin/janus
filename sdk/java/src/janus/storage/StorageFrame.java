package janus.storage;

import java.io.*;
import java.util.*;

/** Existing Janus executable storage producer contract. The app owns atomic CAS. */
public final class StorageFrame {
    private StorageFrame(){}
    public static final int LIMIT=8*1024*1024;
    public interface Owner {
        Map<String,Object> read() throws Exception;
        boolean commit(Map<String,Object> prior,Map<String,Object> next)throws Exception;
    }
    private static void snapshot(Object value,boolean requireMeta){
        Map<String,Object> s=Json.object(value);Json.object(s.get("state"));
        if(requireMeta||s.containsKey("meta"))Json.object(s.get("meta"));
    }
    public static byte[] handle(byte[] frame,Owner owner)throws Exception {
        if(frame.length==0||frame.length>LIMIT||frame[frame.length-1]!=10)throw new IOException("invalid storage request frame");
        for(int i=0;i<frame.length-1;i++)if(frame[i]==10||frame[i]==13)throw new IOException("invalid storage request frame");
        Map<String,Object> request=Json.object(Json.parse(Arrays.copyOf(frame,frame.length-1)));
        if(!request.keySet().equals(Set.of("op","args"))||!(request.get("args") instanceof List<?> args))throw new IOException("invalid storage request envelope");
        Object result;
        if("read".equals(request.get("op"))&&args.isEmpty()){
            result=owner.read();snapshot(result,false);
        }else if("commit".equals(request.get("op"))&&args.size()==2){
            snapshot(args.get(0),false);snapshot(args.get(1),true);
            result=owner.commit(Json.object(args.get(0)),Json.object(args.get(1)));
        }else throw new IOException("invalid storage operation");
        byte[] body=Json.encode(Map.of("result",result));
        if(body.length>=LIMIT)throw new IOException("storage reply exceeds 8 MiB");
        byte[] reply=Arrays.copyOf(body,body.length+1);reply[body.length]=10;return reply;
    }
    /** Read a bounded full frame and EOF before invoking the application. */
    public static void serve(InputStream in,OutputStream out,Owner owner)throws Exception{
        byte[] frame=in.readNBytes(LIMIT+1);
        if(frame.length>LIMIT||in.read()!=-1)throw new IOException("storage request exceeds 8 MiB");
        byte[] reply=handle(frame,owner);out.write(reply);out.flush();
    }
}
