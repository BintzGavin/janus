import javax.tools.ToolProvider;
class Compile {
 public static void main(String[] args) {
  var compiler=ToolProvider.getSystemJavaCompiler();
  if(compiler==null||compiler.run(null,System.out,System.err,args)!=0)System.exit(1);
 }
}
