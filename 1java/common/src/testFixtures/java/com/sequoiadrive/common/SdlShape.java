package com.sequoiadrive.common;

import graphql.language.Argument;
import graphql.language.AstPrinter;
import graphql.language.Description;
import graphql.language.Directive;
import graphql.language.EnumTypeDefinition;
import graphql.language.EnumValueDefinition;
import graphql.language.FieldDefinition;
import graphql.language.InputValueDefinition;
import graphql.language.ObjectTypeDefinition;
import graphql.language.ScalarTypeDefinition;
import graphql.language.TypeDefinition;
import graphql.schema.idl.SchemaParser;
import graphql.schema.idl.TypeDefinitionRegistry;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * An order- and whitespace-free view of an SDL: one line per type, field (with arguments and nullability),
 * enum value set and directive, plus descriptions. Used to compare a subgraph's {@code _service { sdl }} with its
 * contract file. Federation machinery ({@code _Service}, {@code _Any}, {@code _Entity}, {@code _entities},
 * {@code _service}, {@code link__*}, {@code federation__*}) and DGS's own {@code ErrorType} and {@code ErrorDetail}
 * enums (always loaded by DGS from {@code META-INF/schema} of {@code graphql-error-types}) are left out.
 */
public final class SdlShape {
    private static final Set<String> DGS_TYPES = Set.of("ErrorType", "ErrorDetail");

    private SdlShape() {}

    public static Set<String> of(String sdl) {
        TypeDefinitionRegistry registry = new SchemaParser().parse(sdl);
        Set<String> lines = new TreeSet<>();
        Stream.concat(registry.types().values().stream(), registry.scalars().values().stream())
                .filter(t -> !ignored(t.getName()))
                .forEach(t -> add(lines, t));
        registry.objectTypeExtensions().values().stream().flatMap(List::stream)
                .filter(t -> !ignored(t.getName()))
                .forEach(t -> add(lines, t));
        return lines;
    }

    private static boolean ignored(String name) {
        return name.startsWith("_") || name.startsWith("link__") || name.startsWith("federation__")
                || DGS_TYPES.contains(name);
    }

    private static void add(Set<String> lines, TypeDefinition<?> type) {
        String name = type.getName();
        if (type instanceof ScalarTypeDefinition s) {
            if (List.of("String", "Int", "Float", "Boolean", "ID").contains(name)) {
                return;
            }
            lines.add("scalar " + name + described(s.getDescription()));
        } else if (type instanceof EnumTypeDefinition e) {
            lines.add("enum " + name + " = " + e.getEnumValueDefinitions().stream().map(EnumValueDefinition::getName)
                    .sorted().collect(Collectors.joining(",")) + described(e.getDescription()));
        } else if (type instanceof ObjectTypeDefinition o) {
            lines.add("type " + name + o.getDirectives().stream().map(SdlShape::directive).sorted().collect(Collectors.joining())
                    + described(o.getDescription()));
            for (FieldDefinition f : o.getFieldDefinitions()) {
                if (f.getName().startsWith("_")) {
                    continue;
                }
                String args = f.getInputValueDefinitions().stream().map(SdlShape::argument).sorted().collect(Collectors.joining(","));
                lines.add("field " + name + "." + f.getName() + "(" + args + "): " + AstPrinter.printAst(f.getType())
                        + described(f.getDescription()));
            }
        } else {
            lines.add("unexpected " + type.getClass().getSimpleName() + " " + name);
        }
    }

    private static String argument(InputValueDefinition a) {
        String value = a.getDefaultValue() == null ? "" : "=" + AstPrinter.printAst(a.getDefaultValue());
        return a.getName() + ":" + AstPrinter.printAst(a.getType()) + value;
    }

    /** {@code @key(fields: "id")} and {@code @key(fields : "id", resolvable : true)} are the same. */
    private static String directive(Directive d) {
        Set<String> args = new TreeSet<>();
        for (Argument a : d.getArguments()) {
            args.add(a.getName() + ":" + AstPrinter.printAst(a.getValue()));
        }
        if (d.getName().equals("key") && d.getArgument("resolvable") == null) {
            args.add("resolvable:true");
        }
        return " @" + d.getName() + "(" + String.join(",", args) + ")";
    }

    private static String described(Description d) {
        return d == null ? "" : " \"" + d.getContent().strip().replaceAll("\\s+", " ") + "\"";
    }
}
