module h_reduction_8input (
    input signed [15:0] p0,
    input signed [15:0] p1,
    input signed [15:0] p2,
    input signed [15:0] p3,
    input signed [15:0] p4,
    input signed [15:0] p5,
    input signed [15:0] p6,
    input signed [15:0] p7,

    output signed [18:0] reduction_out
);

    wire signed [18:0] sum01;
    wire signed [18:0] sum23;
    wire signed [18:0] sum45;
    wire signed [18:0] sum67;

    wire signed [18:0] sum0123;
    wire signed [18:0] sum4567;

    assign sum01 = p0 + p1;
    assign sum23 = p2 + p3;
    assign sum45 = p4 + p5;
    assign sum67 = p6 + p7;

    assign sum0123 = sum01 + sum23;
    assign sum4567 = sum45 + sum67;

    assign reduction_out = sum0123 + sum4567;

endmodule