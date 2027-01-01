package janus.storage;

import java.math.BigDecimal;
import java.util.*;
import java.nio.*;
import java.nio.charset.*;

/** Strict portable JSON for Janus storage frames, not a general JSON library. */
public final class Json {
    private Json() {}
    private static final int MAX_DEPTH=128;
    private static final BigDecimal MAX_SAFE=new BigDecimal("9007199254740991");

    public static Object parse(byte[] bytes) {
        final String text;
        try { text=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString(); }
        catch(CharacterCodingException e){throw new IllegalArgumentException("invalid JSON UTF-8",e);}
        Parser p=new Parser(text);Object value=p.value(0);p.space();if(p.i!=text.length())throw bad();
        return value;
    }
    public static byte[] encode(Object value) {
        StringBuilder out=new StringBuilder();write(value,out,0);
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }
    @SuppressWarnings("unchecked")
    public static Map<String,Object> object(Object value) {
        if(!(value instanceof Map<?,?> m)||m.keySet().stream().anyMatch(k->!(k instanceof String)))
            throw new IllegalArgumentException("expected JSON object");
        return (Map<String,Object>)m;
    }
    private static IllegalArgumentException bad(){return new IllegalArgumentException("invalid storage JSON");}
    private static BigDecimal number(String token) {
        if(token.length()>128)throw bad();
        try {
            BigDecimal n=new BigDecimal(token);double d=n.doubleValue();
            if(!Double.isFinite(d)||(d==0.0&&token.startsWith("-"))||
               (d!=0.0&&Math.abs(d)<Double.MIN_NORMAL)||
               (Math.rint(d)==d&&Math.abs(d)>MAX_SAFE.doubleValue()))throw bad();
            // Match the portable JS numeric model. Do not accept a value that
            // silently changes when the cooperating JS client reads it.
            if(n.compareTo(BigDecimal.valueOf(d))!=0)throw bad();
            return n.stripTrailingZeros();
        } catch(NumberFormatException|ArithmeticException e){throw bad();}
    }
    private static void validString(String s) {
        for(int i=0;i<s.length();i++){
            char c=s.charAt(i);
            if(Character.isHighSurrogate(c)){
                if(++i>=s.length()||!Character.isLowSurrogate(s.charAt(i)))throw bad();
            } else if(Character.isLowSurrogate(c))throw bad();
        }
    }
    private static void string(String s,StringBuilder out){
        validString(s);out.append('"');
        for(int i=0;i<s.length();i++){
            char c=s.charAt(i);
            switch(c){
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\b' -> out.append("\\b");
                case '\f' -> out.append("\\f");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> { if(c<32)out.append(String.format("\\u%04x",(int)c));else out.append(c);}
            }
        }out.append('"');
    }
    private static void write(Object x,StringBuilder out,int depth){
        if(depth>MAX_DEPTH)throw bad();
        if(x==null){out.append("null");return;}
        if(x instanceof Boolean b){out.append(b);return;}
        if(x instanceof String s){string(s,out);return;}
        if(x instanceof BigDecimal||x instanceof Integer||x instanceof Long||x instanceof Short||x instanceof Byte||x instanceof Double){
            BigDecimal n=number(x.toString());out.append(n.scale()<=0?n.toPlainString():n.toString());return;
        }
        if(x instanceof Map<?,?> m){
            out.append('{');boolean first=true;Set<String> keys=new HashSet<>();
            for(var e:m.entrySet()){
                if(!(e.getKey() instanceof String key)||!keys.add(key))throw bad();
                if(!first)out.append(',');first=false;string(key,out);out.append(':');write(e.getValue(),out,depth+1);
            }out.append('}');return;
        }
        if(x instanceof List<?> a){
            out.append('[');boolean first=true;for(Object v:a){if(!first)out.append(',');first=false;write(v,out,depth+1);}out.append(']');return;
        }throw bad();
    }
    private static final class Parser {
        final String s;int i;
        Parser(String s){this.s=s;}
        void space(){while(i<s.length()&&" \t\r\n".indexOf(s.charAt(i))>=0)i++;}
        boolean take(char c){space();if(i<s.length()&&s.charAt(i)==c){i++;return true;}return false;}
        void expect(char c){if(!take(c))throw bad();}
        Object value(int depth){
            if(depth>MAX_DEPTH)throw bad();space();if(i>=s.length())throw bad();
            char c=s.charAt(i);
            if(c=='{'){
                i++;Map<String,Object> m=new LinkedHashMap<>();if(take('}'))return m;
                do{space();if(i>=s.length()||s.charAt(i)!='"')throw bad();String k=str();if(m.containsKey(k))throw bad();expect(':');m.put(k,value(depth+1));}while(take(','));
                expect('}');return m;
            }
            if(c=='['){i++;List<Object>a=new ArrayList<>();if(take(']'))return a;
                do{a.add(value(depth+1));}while(take(','));expect(']');return a;}
            if(c=='"')return str();
            if(s.startsWith("true",i)){i+=4;return true;}if(s.startsWith("false",i)){i+=5;return false;}if(s.startsWith("null",i)){i+=4;return null;}
            int start=i;if(c=='-')i++;
            if(i>=s.length())throw bad();
            if(s.charAt(i)=='0')i++;
            else{if(s.charAt(i)<'1'||s.charAt(i)>'9')throw bad();digits();}
            if(i<s.length()&&s.charAt(i)=='.'){i++;digits();}
            if(i<s.length()&&(s.charAt(i)=='e'||s.charAt(i)=='E')){i++;if(i<s.length()&&(s.charAt(i)=='+'||s.charAt(i)=='-'))i++;digits();}
            return number(s.substring(start,i));
        }
        void digits(){int start=i;while(i<s.length()&&s.charAt(i)>='0'&&s.charAt(i)<='9')i++;if(i==start)throw bad();}
        String str(){
            if(s.charAt(i++)!='"')throw bad();StringBuilder b=new StringBuilder();
            while(i<s.length()){
                char c=s.charAt(i++);if(c=='"'){String v=b.toString();validString(v);return v;}
                if(c<32)throw bad();if(c!='\\'){b.append(c);continue;}if(i>=s.length())throw bad();
                switch(s.charAt(i++)){
                    case '"','\\','/' -> b.append(s.charAt(i-1));
                    case 'b' -> b.append('\b');case 'f' -> b.append('\f');case 'n' -> b.append('\n');case 'r' -> b.append('\r');case 't' -> b.append('\t');
                    case 'u' -> {if(i+4>s.length())throw bad();int v=0;for(int j=0;j<4;j++){char h=s.charAt(i++);int n=h>='0'&&h<='9'?h-'0':h>='a'&&h<='f'?h-'a'+10:h>='A'&&h<='F'?h-'A'+10:-1;if(n<0)throw bad();v=v*16+n;}b.append((char)v);}
                    default -> throw bad();
                }
            }throw bad();
        }
    }
}
