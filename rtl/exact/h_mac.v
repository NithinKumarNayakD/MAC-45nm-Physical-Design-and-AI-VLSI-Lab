module h_mac (
    input signed [7:0] a0,
    input signed [7:0] a1,
    input signed [7:0] a2,
    input signed [7:0] a3,
    input signed [7:0] a4,
    input signed [7:0] a5,
    input signed [7:0] a6,
    input signed [7:0] a7,

    input signed [7:0] b0,
    input signed [7:0] b1,
    input signed [7:0] b2,
    input signed [7:0] b3,
    input signed [7:0] b4,
    input signed [7:0] b5,
    input signed [7:0] b6,
    input signed [7:0] b7,

    input signed [31:0] acc_in,

    output signed [31:0] mac_out
);

    wire signed [15:0] p0;
    wire signed [15:0] p1;
    wire signed [15:0] p2;
    wire signed [15:0] p3;
    wire signed [15:0] p4;
    wire signed [15:0] p5;
    wire signed [15:0] p6;
    wire signed [15:0] p7;

    wire signed [18:0] reduction_result;

    // Eight H-Mults

    h_mult_8bit m0 (
        .a(a0),
        .b(b0),
        .product(p0)
    );

    h_mult_8bit m1 (
        .a(a1),
        .b(b1),
        .product(p1)
    );

    h_mult_8bit m2 (
        .a(a2),
        .b(b2),
        .product(p2)
    );

    h_mult_8bit m3 (
        .a(a3),
        .b(b3),
        .product(p3)
    );

    h_mult_8bit m4 (
        .a(a4),
        .b(b4),
        .product(p4)
    );

    h_mult_8bit m5 (
        .a(a5),
        .b(b5),
        .product(p5)
    );

    h_mult_8bit m6 (
        .a(a6),
        .b(b6),
        .product(p6)
    );

    h_mult_8bit m7 (
        .a(a7),
        .b(b7),
        .product(p7)
    );

    // Reduction

    h_reduction_8input reduction (
        .p0(p0),
        .p1(p1),
        .p2(p2),
        .p3(p3),
        .p4(p4),
        .p5(p5),
        .p6(p6),
        .p7(p7),
        .reduction_out(reduction_result)
    );

    // 19-bit reduction result to 32-bit accumulator

    assign mac_out =
        acc_in +
        {{13{reduction_result[18]}}, reduction_result};

endmodule