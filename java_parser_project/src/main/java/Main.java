import com.github.javaparser.StaticJavaParser;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.ImportDeclaration;
import com.github.javaparser.ast.Modifier;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.Parameter;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;

import model.MethodInfo;

import java.io.File;
import java.io.FileWriter;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * Point d'entree de l'analyseur AST (JavaParser).
 *
 * Deux modes :
 *  - Fichier unique : comportement historique, pour le projet par defaut
 *    (java_parser_project/src/main/java/Calculator.java).
 *  - Dossier : parcourt recursivement tous les .java sous ce dossier et
 *    agrege les methodes de toutes les classes trouvees. C'est ce mode qui
 *    est utilise pour analyser un depot GitHub clone en entier.
 *
 * Les chemins source/sortie sont lus depuis des VARIABLES D'ENVIRONNEMENT
 * (AST_SOURCE_ROOT, AST_OUTPUT_PATH) plutot que des arguments en ligne de
 * commande : exec-maven-plugin decoupe -Dexec.args sur les espaces, ce qui
 * casse des chemins Windows contenant des espaces ou des parentheses
 * (ex: "AutoUnitTestGenerator (1)"). Les arguments args[] restent lus en
 * repli, pour un usage manuel simple sans espaces dans le chemin.
 */
public class Main {

    public static void main(String[] args) throws Exception {

        String targetPath = System.getenv("AST_SOURCE_ROOT");
        if (targetPath == null || targetPath.isEmpty()) {
            targetPath = args.length > 0 ? args[0] : "src/main/java/Calculator.java";
        }

        String outputPath = System.getenv("AST_OUTPUT_PATH");
        if (outputPath == null || outputPath.isEmpty()) {
            outputPath = args.length > 1 ? args[1] : "../outputs/parsed_code.json";
        }

        File target = new File(targetPath);

        if (!target.exists()) {
            File fallback = new File("java_parser_project/" + targetPath);
            if (fallback.exists()) {
                target = fallback;
            } else {
                System.err.println("Fichier ou dossier non trouve : " + target.getAbsolutePath());
                System.exit(1);
            }
        }

        List<File> javaFiles = new ArrayList<>();

        if (target.isDirectory()) {
            try (Stream<Path> walk = Files.walk(target.toPath())) {
                walk.filter(p -> p.toString().endsWith(".java"))
                        .forEach(p -> javaFiles.add(p.toFile()));
            }
        } else {
            javaFiles.add(target);
        }

        System.out.println("===== Analyse de " + javaFiles.size() + " fichier(s) Java =====");

        Gson gson = new GsonBuilder().setPrettyPrinting().create();
        List<MethodInfo> methods = new ArrayList<>();

        for (File file : javaFiles) {

            CompilationUnit cu;

            try {
                cu = StaticJavaParser.parse(file);
            } catch (Exception parseError) {
                System.err.println("Ignore (non parsable) : " + file + " -> " + parseError.getMessage());
                continue;
            }

            String packageName = cu.getPackageDeclaration()
                    .map(pd -> pd.getNameAsString())
                    .orElse("");

            List<String> importLines = cu.getImports().stream()
                    .map(ImportDeclaration::toString)
                    .map(String::trim)
                    .collect(Collectors.toList());

            String classSource;
            try {
                classSource = new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
            } catch (IOException readError) {
                classSource = "";
            }

            for (ClassOrInterfaceDeclaration classe : cu.findAll(ClassOrInterfaceDeclaration.class)) {

                for (MethodDeclaration methode : classe.getMethods()) {

                    // Seules les methodes appelables depuis une classe de
                    // test EXTERNE ont un sens a tester : public ou
                    // protected. Une methode private ne compilerait jamais
                    // dans le test genere (contrairement a l'ancienne
                    // extraction JSON qui ne filtrait pas du tout).
                    boolean isPublic = methode.getModifiers().stream()
                            .anyMatch(m -> m.getKeyword() == Modifier.Keyword.PUBLIC);
                    boolean isProtected = methode.getModifiers().stream()
                            .anyMatch(m -> m.getKeyword() == Modifier.Keyword.PROTECTED);

                    if (!isPublic && !isProtected) {
                        continue;
                    }

                    if (methode.getNameAsString().equals("main")) {
                        continue;
                    }

                    MethodInfo info = new MethodInfo();

                    info.setClassName(classe.getNameAsString());
                    info.setPackageName(packageName);
                    info.setName(methode.getNameAsString());
                    info.setReturnType(methode.getTypeAsString());
                    info.setSourceFile(file.getAbsolutePath());
                    info.setSourceImports(importLines);
                    info.setClassSource(classSource);

                    for (Parameter param : methode.getParameters()) {
                        info.getParameters().add(param.getTypeAsString() + " " + param.getNameAsString());
                    }

                    String body = methode.getBody().map(Object::toString).orElse("");
                    info.setBody(body);

                    methode.getModifiers().forEach(mod ->
                            info.getModifiers().add(mod.getKeyword().asString()));

                    methode.getAnnotations().forEach(annotation ->
                            info.getAnnotations().add(annotation.getNameAsString()));

                    methods.add(info);

                    System.out.println("Methode retenue : " + classe.getNameAsString()
                            + "." + info.getName() + " (" + file.getName() + ")");
                }
            }
        }

        String json = gson.toJson(methods);

        try {
            File outputFile = new File(outputPath);
            File parent = outputFile.getParentFile();
            if (parent != null) {
                parent.mkdirs();
            }
            try (FileWriter writer = new FileWriter(outputFile, StandardCharsets.UTF_8)) {
                writer.write(json);
            }
            System.out.println("JSON sauvegarde : " + outputFile.getAbsolutePath());
        } catch (IOException writeError) {
            writeError.printStackTrace();
        }

        System.out.println("===== " + methods.size() + " methode(s) publique(s)/protegee(s) retenue(s) =====");
    }

}
