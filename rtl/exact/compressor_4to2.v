module compressor_4to2 (
    input x1,
    input x2,
    input x3,
    input x4,
    input cin,
    output sum,
    output carry,
    output cout
);

    wire s1;
    wire c1;
    wire c2;

    full_adder fa1 (
        .a(x1),
        .b(x2),
        .cin(x3),
        .sum(s1),
        .cout(c1)
    );

    full_adder fa2 (
        .a(s1),
        .b(x4),
        .cin(cin),
        .sum(sum),
        .cout(c2)
    );

    assign carry = c1;
    assign cout = c2;

endmodule