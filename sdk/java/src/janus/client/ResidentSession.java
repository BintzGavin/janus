package janus.client;

import janus.storage.Json;
import java.io.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.*;

/** Serial typed client for the existing trusted Janus resident supervisor. */
public final class ResidentSession implements AutoCloseable {
    public enum Order {MIN,MAX}
    public enum Action {ADOPT,UNDO}
    public record Review(String id,long revision,String status,Integer winner,Integer index,
                         String metric,Order order,String receipt,List<?> quotes,
                         Map<String,Object> raw) {
        public Review {
            raw=Json.object(freeze(raw));quotes=(List<?>)freeze(quotes);
        }
    }
    public record Receipt(String id,String key,long base,String parent,Map<String,Object> state,
                          Map<String,Object> raw) {}
    private static final int LIMIT=1024*1024;
    private static final byte[] READY="{\"ready\":true}\n".getBytes(StandardCharsets.UTF_8);
    private final InputStream in;
    private final OutputStream out;
    private final String owner;
    private boolean active;
    private ResidentSession(InputStream in,OutputStream out,String owner){
        this.in=new BufferedInputStream(Objects.requireNonNull(in));this.out=Objects.requireNonNull(out);this.owner=owner;
    }
    private static void argument(boolean ok,String message){if(!ok)throw new IllegalArgumentException(message);}
    private static void require(boolean ok){if(!ok)throw new IllegalArgumentException("mismatched resident response");}
    private static String token(String s){argument(s!=null&&!s.isEmpty()&&s.indexOf(0)<0,"expected nonempty identity");return s;}
    private static String reviewId(String s){argument(s!=null&&s.matches("[0-9a-f]{64}"),"invalid review ID");return s;}
    private static String receiptId(String s){argument(s!=null&&s.matches("[0-9a-f]{32}"),"invalid receipt ID");return s;}
    private static String requestKey(String s){argument(s!=null&&s.matches("[\\x20-\\x7e]{1,128}"),"invalid request key");return s;}
    public static ResidentSession open(InputStream in,OutputStream out,String target,String originalOwner)throws IOException{
        argument(Path.of(token(target)).isAbsolute(),"absolute trusted target required");
        ResidentSession s=new ResidentSession(in,out,token(originalOwner));
        if(!Arrays.equals(s.line(LIMIT-READY.length),READY))throw new IOException("unconfirmed resident greeting");
        s.active=true;return s;
    }
    public boolean isActive(){return active;}
    /** Logical close only. The app exits and the supervisor owns process and pipe cleanup. */
    @Override public void close(){active=false;}
    private byte[] line(int limit)throws IOException{
        ByteArrayOutputStream row=new ByteArrayOutputStream();
        for(int i=0;i<limit;i++){
            int b=in.read();if(b<0)throw new EOFException("resident reply unavailable");
            if(b==13)throw new IOException("invalid resident reply frame");
            row.write(b);if(b==10)return row.toByteArray();
        }throw new IOException("resident reply exceeds limit");
    }
    private void ensureActive(){if(!active)throw new IllegalStateException("resident session closed");}
    @FunctionalInterface private interface Checked<T>{T run()throws IOException;}
    private <T>T checked(Checked<T> action)throws IOException{
        ensureActive();
        try{return action.run();}
        catch(IOException|RuntimeException e){close();throw new IOException("unconfirmed resident operation; reopen original owner and recover original key; no retry",e);}
    }
    // Construct and validate request bytes before dispatch; a local malformed
    // argument has no write effects and does not retire the active session.
    private byte[] request(String op,List<?> args){
        byte[] body=Json.encode(Map.of("op",op,"args",args));
        argument(body.length<LIMIT,"resident request exceeds limit");
        byte[] frame=Arrays.copyOf(body,body.length+1);frame[body.length]=10;return frame;
    }
    private Object exchange(byte[] request)throws IOException{
        out.write(request);out.flush();byte[] row=line(LIMIT-READY.length);
        Map<String,Object> response=Json.object(Json.parse(Arrays.copyOf(row,row.length-1)));
        require(response.keySet().equals(Set.of("result"))||response.keySet().equals(Set.of("error"))&&response.get("error") instanceof String);
        if(response.containsKey("error"))throw new IOException("resident provider refused operation");
        return response.get("result");
    }
    private static String str(Map<String,Object> m,String k){Object x=m.get(k);require(x instanceof String s&&!s.isEmpty()&&s.indexOf(0)<0);return (String)x;}
    private static String nullable(Map<String,Object> m,String k){require(m.containsKey(k));return m.get(k)==null?null:str(m,k);}
    private static long integer(Object n){
        require(n instanceof BigDecimal);long x=((BigDecimal)n).longValueExact();require(x>=0&&x<=9007199254740991L);return x;
    }
    private static Integer index(Map<String,Object> m,String k,int size){
        require(m.containsKey(k));if(m.get(k)==null)return null;
        long value=integer(m.get(k));require(value<size);return (int)value;
    }
    private static Object freeze(Object x){
        if(x instanceof Map<?,?>){Map<String,Object> m=new LinkedHashMap<>();Json.object(x).forEach((k,v)->m.put(k,freeze(v)));return Collections.unmodifiableMap(m);}
        if(x instanceof List<?> a){List<Object> l=new ArrayList<>();for(Object v:a)l.add(freeze(v));return Collections.unmodifiableList(l);}
        return x;
    }
    private Review decodeReview(Object result){
        Map<String,Object> m=Json.object(freeze(result));String id=str(m,"id"),status=str(m,"status");
        require(id.matches("[0-9a-f]{64}")&&Set.of("prepared","adopted","reversed").contains(status));
        require(m.get("quotes") instanceof List<?>);List<?> quotes=(List<?>)m.get("quotes");require(!quotes.isEmpty()&&quotes.size()<=256);
        for(Object q:quotes)Json.object(q);
        Integer winner=index(m,"winner",quotes.size()),selected=index(m,"index",quotes.size());
        String receipt=nullable(m,"receipt"),ord=str(m,"order");require(ord.equals("min")||ord.equals("max"));
        require(status.equals("prepared")?(selected==null&&receipt==null):(selected!=null&&receipt!=null&&receipt.matches("[0-9a-f]{32}")));
        return new Review(id,integer(m.get("revision")),status,winner,selected,str(m,"metric"),Order.valueOf(ord.toUpperCase(Locale.ROOT)),receipt,quotes,m);
    }
    private Receipt receipt(Review review,Action action,Object result){
        Map<String,Object> m=Json.object(result);
        String id=str(m,"id"),key=str(m,"key"),parent=nullable(m,"parent");long base=integer(m.get("base"));
        boolean undo=action==Action.UNDO;
        require(id.matches("[0-9a-f]{32}")&&key.equals((undo?"hu":"ha")+review.id.substring(0,30))
            &&base==review.revision+(undo?1:0));
        Map<String,Object> state=Json.object(m.get("state"));
        require(m.containsKey("input")&&m.containsKey("quote"));
        if(undo)require(parent!=null&&parent.matches("[0-9a-f]{32}")&&m.get("input")==null&&m.get("quote")==null);
        else {require(parent==null&&review.index!=null&&review.raw.get("inputs") instanceof List<?>);
            List<?> choices=(List<?>)review.raw.get("inputs");require(choices.size()==review.quotes.size()&&
                Objects.equals(m.get("input"),choices.get(review.index))&&Objects.equals(m.get("quote"),review.quotes.get(review.index)));
            Json.object(m.get("input"));Json.object(m.get("quote"));
        }
        return new Receipt(id,key,base,parent,state,m);
    }
    private Review inspectWire(String id)throws IOException{
        Review r=decodeReview(exchange(request("inspect",List.of(id))));
        require(r.id.equals(id)&&owner.equals(str(r.raw,"owner"))&&r.raw.get("inputs") instanceof List<?>);
        require(((List<?>)r.raw.get("inputs")).size()==r.quotes.size());
        for(Object x:(List<?>)r.raw.get("inputs"))Json.object(x);
        require(r.raw.containsKey("adopt")&&r.raw.containsKey("undo"));
        if(r.status.equals("prepared"))require(r.raw.get("adopt")==null&&r.raw.get("undo")==null);
        else{
            Receipt a=receipt(r,Action.ADOPT,r.raw.get("adopt"));
            if(r.status.equals("adopted"))require(a.id.equals(r.receipt)&&r.raw.get("undo")==null);
            else{Receipt u=receipt(r,Action.UNDO,r.raw.get("undo"));require(u.id.equals(r.receipt)&&a.id.equals(u.parent));}
        }
        return r;
    }
    private static boolean sameDecision(Review a,Review b){
        return a.id.equals(b.id)&&a.revision==b.revision&&a.status.equals(b.status)&&
            Objects.equals(a.winner,b.winner)&&Objects.equals(a.index,b.index)&&a.metric.equals(b.metric)&&
            a.order==b.order&&Objects.equals(a.receipt,b.receipt)&&a.quotes.equals(b.quotes)&&
            Objects.equals(a.raw.get("prior"),b.raw.get("prior"))&&Objects.equals(a.raw.get("delta"),b.raw.get("delta"));
    }
    private Receipt recoverWire(Review r,Action a,String key,String expectedParent)throws IOException{
        boolean undo=a==Action.UNDO;
        require(!r.status.equals("prepared")&&(!undo||r.status.equals("reversed")));
        var keys=Json.object(r.raw.get("requests"));
        require(key.equals(keys.get(undo?"undo":"adopt")));
        Receipt saved=receipt(r,a,r.raw.get(undo?"undo":"adopt"));
        if(undo)require(expectedParent.equals(saved.parent));
        Receipt recovered=receipt(r,a,exchange(request("recover",List.of(r.id,undo?"undo":"adopt",key))));
        require(saved.raw.equals(recovered.raw));return recovered;
    }
    public Map<String,Object> state()throws IOException{return checked(()->Json.object(exchange(request("state",List.of()))));}
    public List<?> history()throws IOException{return checked(()->{Object x=exchange(request("history",List.of()));require(x instanceof List<?>);return (List<?>)x;});}
    public Review review(List<?> alternatives,String metric,Order order)throws IOException {
        ensureActive();argument(alternatives!=null&&!alternatives.isEmpty()&&alternatives.size()<=256,"expected 1–256 choices");
        for(Object x:alternatives)Json.object(x);token(metric);Objects.requireNonNull(order);
        byte[] frame=request("review",List.of(alternatives,metric,order.name().toLowerCase(Locale.ROOT)));
        List<?> expected=(List<?>)((List<?>)Json.object(Json.parse(Arrays.copyOf(frame,frame.length-1))).get("args")).get(0);
        return checked(()->{
            Review r=decodeReview(exchange(frame));Review confirmed=inspectWire(r.id);
            require(sameDecision(r,confirmed)&&confirmed.metric.equals(metric)&&confirmed.order==order&&
                confirmed.status.equals("prepared")&&expected.equals(confirmed.raw.get("inputs")));
            return confirmed;
        });
    }
    public Review inspect(String id)throws IOException{reviewId(id);return checked(()->{
        Review r=inspectWire(id);require(r.raw.equals(inspectWire(id).raw));return r;
    });}
    public Review resume()throws IOException{return checked(()->{
        Review r=decodeReview(exchange(request("resume",List.of())));
        Review confirmed=inspectWire(r.id);require(sameDecision(r,confirmed));
        // Resume response does not contain inputs. Independently confirm the
        // complete inspected evidence, including input alternatives, before display.
        require(confirmed.raw.equals(inspectWire(r.id).raw));return confirmed;
    });}
    /** Restore previously confirmed full evidence from the application's durable intent. */
    public Review restoreReview(Map<String,Object> previouslyConfirmed)throws IOException{
        ensureActive();
        Review expected=decodeReview(Json.parse(Json.encode(previouslyConfirmed)));
        argument(expected.status.equals("prepared")&&owner.equals(expected.raw.get("owner")),"expected original prepared review evidence");
        return checked(()->{
            Review current=inspectWire(expected.id);require(expected.raw.equals(current.raw));return current;
        });
    }
    /** Explicit selection from confirmed immutable evidence; re-inspect before dispatch. */
    public Receipt approve(Review expected,int selected,String approvalKey)throws IOException{
        ensureActive();Objects.requireNonNull(expected);requestKey(approvalKey);
        argument(expected.status.equals("prepared")&&owner.equals(expected.raw.get("owner"))&&expected.equals(decodeReview(expected.raw)),"expected original prepared review");
        argument(selected>=0&&selected<expected.quotes.size(),"invalid selection");
        String id=expected.id;
        byte[] frame=request("approveKeyed",List.of(id,selected,approvalKey));
        return checked(()->{
            Review before=inspectWire(id);require(expected.raw.equals(before.raw));
            Review r=decodeReview(exchange(frame));
            require(r.id.equals(id)&&r.status.equals("adopted")&&Objects.equals(r.index,selected));
            Review inspected=inspectWire(id);require(sameDecision(r,inspected)&&inspected.revision==expected.revision&&
                inspected.metric.equals(expected.metric)&&inspected.order==expected.order&&
                Objects.equals(inspected.winner,expected.winner)&&inspected.quotes.equals(expected.quotes)&&
                Objects.equals(inspected.raw.get("inputs"),expected.raw.get("inputs")));
            return recoverWire(inspected,Action.ADOPT,approvalKey,null);
        });
    }
    public Receipt recoverAdoption(String id,String approvalKey)throws IOException{
        ensureActive();reviewId(id);requestKey(approvalKey);
        return checked(()->recoverWire(inspectWire(id),Action.ADOPT,approvalKey,null));
    }
    public Receipt recoverReversal(String id,String reversalKey,String originalAdoptionReceipt)throws IOException{
        ensureActive();reviewId(id);requestKey(reversalKey);receiptId(originalAdoptionReceipt);
        return checked(()->recoverWire(inspectWire(id),Action.UNDO,reversalKey,originalAdoptionReceipt));
    }
    /** Requires the prior approval key AND its independently saved/recovered receipt ID. */
    public Receipt undo(String id,String reversalKey,String originalApprovalKey,String originalAdoptionReceipt)throws IOException{
        ensureActive();reviewId(id);requestKey(reversalKey);requestKey(originalApprovalKey);receiptId(originalAdoptionReceipt);
        argument(!reversalKey.equals(originalApprovalKey),"reversal requires a distinct key");
        byte[] frame=request("undoKeyed",List.of(id,reversalKey,originalApprovalKey));
        return checked(()->{
            Review prior=inspectWire(id);require(prior.status.equals("adopted"));
            Receipt adoption=recoverWire(prior,Action.ADOPT,originalApprovalKey,null);require(adoption.id.equals(originalAdoptionReceipt));
            Review r=decodeReview(exchange(frame));require(r.id.equals(id)&&r.status.equals("reversed")&&Objects.equals(r.index,prior.index));
            Review inspected=inspectWire(id);require(sameDecision(r,inspected)&&r.revision==prior.revision&&r.metric.equals(prior.metric)&&r.order==prior.order&&r.quotes.equals(prior.quotes));
            return recoverWire(inspected,Action.UNDO,reversalKey,originalAdoptionReceipt);
        });
    }
}
